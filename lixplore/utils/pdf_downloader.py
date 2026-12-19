#!/usr/bin/env python3
"""
PDF Download Integration

Downloads full-text PDFs from various sources:
- PubMed Central (PMC) - Open access
- arXiv - Preprint repository
- DOI resolution - Publisher websites
- SciHub - Optional, user-configured

Respects copyright and prioritizes legal open-access sources.
"""

import os
import requests
import re
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote


# Identify honestly rather than pretending to be a browser
USER_AGENT = "lixplore (+https://github.com/pryndor/Lixplore_cli)"

# PDF download directory
PDF_DIR = os.path.expanduser("~/Lixplore_PDFs")

# SciHub mirrors (user can configure)
SCIHUB_CONFIG = os.path.expanduser("~/.lixplore/scihub_mirror.txt")


def _unpaywall_email() -> Optional[str]:
    """Contact email for Unpaywall, which rejects placeholder addresses (HTTP 422).

    Uses UNPAYWALL_EMAIL, else the PubMed email from config.json /
    PUBMED_EMAIL. Returns None when no real address is configured.
    """
    email = os.environ.get("UNPAYWALL_EMAIL", "").strip()
    if not email:
        try:
            from lixplore.sources import pubmed
            email = pubmed._email or ""
        except Exception:
            email = ""
    if not email or email.endswith("@example.com") or email.endswith("@example.org"):
        return None
    return email


def _unpaywall_pdf_url(doi: str, timeout: int) -> Optional[str]:
    """Ask Unpaywall for an open-access PDF URL for a DOI."""
    email = _unpaywall_email()
    if not doi or not email:
        return None
    url = f"https://api.unpaywall.org/v2/{quote(str(doi).strip(), safe='/')}"
    response = requests.get(url, params={"email": email}, timeout=timeout)
    if response.status_code != 200:
        return None
    data = response.json()
    if data.get('is_oa'):
        best_oa_location = data.get('best_oa_location') or {}
        return best_oa_location.get('url_for_pdf')
    return None


def ensure_pdf_directory():
    """Create PDF download directory if it doesn't exist."""
    if not os.path.exists(PDF_DIR):
        os.makedirs(PDF_DIR, exist_ok=True)


def get_scihub_mirror() -> Optional[str]:
    """
    Get configured SciHub mirror.

    Returns:
        SciHub mirror URL or None if not configured
    """
    if os.path.exists(SCIHUB_CONFIG):
        try:
            with open(SCIHUB_CONFIG, 'r') as f:
                mirror = f.read().strip()
                if mirror:
                    return mirror
        except Exception:
            pass
    return None


def set_scihub_mirror(mirror_url: str):
    """
    Configure SciHub mirror.

    Args:
        mirror_url: SciHub mirror URL (e.g., https://sci-hub.se)
    """
    os.makedirs(os.path.dirname(SCIHUB_CONFIG), exist_ok=True)
    with open(SCIHUB_CONFIG, 'w') as f:
        f.write(mirror_url.strip())
    print(f"SciHub mirror configured: {mirror_url}")


_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                     *(f"LPT{i}" for i in range(1, 10))}


def sanitize_filename(filename: str) -> str:
    """A file name that is valid on Windows, macOS and Linux."""
    filename = re.sub(r'[<>:"/\\|?*]', '', re.sub(r'[\x00-\x1f]', ' ', filename))
    filename = re.sub(r'\s+', ' ', filename)[:200].strip('. ')
    stem = filename.split('.', 1)[0].upper()
    if stem in _WINDOWS_RESERVED:
        filename = "_" + filename
    return filename or "article"


def download_pdf_from_url(url: str, output_path: str, timeout: int = 30) -> bool:
    """Save the PDF at url to output_path. Anything that is not a PDF is rejected."""
    try:
        with requests.get(url, headers={'User-Agent': USER_AGENT}, timeout=timeout, stream=True) as response:
            response.raise_for_status()
            chunks = response.iter_content(chunk_size=65536)
            first = next((c for c in chunks if c), b"")
            # Servers also answer with HTML error or login pages labelled as PDF
            if not first.lstrip()[:5].startswith(b'%PDF'):
                return False
            with open(output_path, 'wb') as f:
                f.write(first)
                for chunk in chunks:
                    f.write(chunk)
        return True
    except (requests.RequestException, OSError):
        try:
            os.remove(output_path)  # partial download
        except OSError:
            pass
        return False


def get_pmcid(article: Dict, lookup: bool = True) -> Optional[str]:
    """
    Find an article's PubMed Central ID ("PMC123"), or None.

    Looks at a 'pmcid'/'pmc' field and the URL (Europe PMC links carry it).
    With lookup=True, converts a PubMed ID through NCBI's ID converter.
    """
    for value in (article.get('pmcid'), article.get('pmc'), article.get('url')):
        match = re.search(r'PMC(\d+)', str(value or ''), re.IGNORECASE)
        if match:
            return f"PMC{match.group(1)}"

    if not lookup:
        return None
    match = re.search(r'pubmed\.ncbi\.nlm\.nih\.gov/(\d+)', str(article.get('url') or ''))
    if not match:
        return None
    try:
        response = requests.get(
            "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/",
            params={"ids": match.group(1), "format": "json", "tool": "lixplore"},
            headers={'User-Agent': USER_AGENT}, timeout=10)
        if response.status_code == 200:
            for record in response.json().get("records", []):
                if record.get("pmcid"):
                    return record["pmcid"]
    except (requests.RequestException, ValueError):
        pass
    return None


PMC_OPEN_DATA = "https://pmc-oa-opendata.s3.amazonaws.com"


def pmc_open_data_pdf_url(pmcid: str) -> Optional[str]:
    """
    PDF URL of a PMC open-access article in NCBI's AWS open-data bucket.

    NCBI's and Europe PMC's websites answer scripts with bot challenges
    instead of the PDF; this bucket is NCBI's sanctioned route for programs.
    Returns None for articles outside the open-access subset or without a PDF.
    """
    try:
        # Keys are versioned (PMC123.1/, PMC123.2/); take the latest version
        listing = requests.get(PMC_OPEN_DATA, params={
            "list-type": "2", "prefix": f"{pmcid}.", "delimiter": "/"}, timeout=10)
        if listing.status_code != 200:
            return None
        versions = re.findall(rf"<Prefix>({re.escape(pmcid)}\.(\d+))/</Prefix>", listing.text)
        if not versions:
            return None
        key = max(versions, key=lambda v: int(v[1]))[0]

        meta = requests.get(f"{PMC_OPEN_DATA}/metadata/{key}.json", timeout=10)
        if meta.status_code != 200:
            return None
        pdf = meta.json().get("pdf_url") or ""
        # "s3://pmc-oa-opendata/PMC123.1/PMC123.1.pdf?md5=..." -> https URL
        match = re.match(r"s3://pmc-oa-opendata/([^?]+)", pdf)
        return f"{PMC_OPEN_DATA}/{match.group(1)}" if match else None
    except (requests.RequestException, ValueError):
        return None


def try_pmc_download(article: Dict, output_dir: str) -> Optional[str]:
    """
    Try downloading from PubMed Central (open access).

    Args:
        article: Article dictionary
        output_dir: Output directory

    Returns:
        Downloaded file path or None
    """
    pmcid = get_pmcid(article)
    if not pmcid:
        return None

    title = article.get('title') or 'article'
    filename = sanitize_filename(f"{title[:100]}.pdf")
    output_path = os.path.join(output_dir, filename)

    pdf_url = pmc_open_data_pdf_url(pmcid)
    if pdf_url and download_pdf_from_url(pdf_url, output_path):
        return output_path

    return None


def try_arxiv_download(article: Dict, output_dir: str) -> Optional[str]:
    """
    Try downloading from arXiv.

    Args:
        article: Article dictionary
        output_dir: Output directory

    Returns:
        Downloaded file path or None
    """
    # Check if article is from arXiv
    if article.get('source', '').lower() != 'arxiv':
        return None

    url = article.get('url', '')
    if not url or 'arxiv' not in url.lower():
        return None

    # Extract arXiv ID
    match = re.search(r'(\d{4}\.\d{4,5})', url)
    if not match:
        return None

    arxiv_id = match.group(1)
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

    title = article.get('title', 'article')
    filename = sanitize_filename(f"{title[:100]}.pdf")
    output_path = os.path.join(output_dir, filename)

    if download_pdf_from_url(pdf_url, output_path):
        return output_path

    return None


def try_doi_resolution(article: Dict, output_dir: str) -> Optional[str]:
    """
    Try resolving DOI to find PDF link.

    Args:
        article: Article dictionary
        output_dir: Output directory

    Returns:
        Downloaded file path or None
    """
    doi = article.get('doi')
    if not doi:
        return None

    # Try common open-access patterns
    # Unpaywall API (open access)
    try:
        pdf_url = _unpaywall_pdf_url(doi, timeout=10)
        if pdf_url:
            title = article.get('title', 'article')
            filename = sanitize_filename(f"{title[:100]}.pdf")
            output_path = os.path.join(output_dir, filename)

            if download_pdf_from_url(pdf_url, output_path):
                return output_path
    except Exception:
        pass

    return None


def try_scihub_download(article: Dict, output_dir: str) -> Optional[str]:
    """
    Try downloading from SciHub (if configured by user).

    Note: SciHub access may violate publisher ToS. User discretion advised.

    Args:
        article: Article dictionary
        output_dir: Output directory

    Returns:
        Downloaded file path or None
    """
    scihub_mirror = get_scihub_mirror()
    if not scihub_mirror:
        return None

    doi = article.get('doi')
    if not doi:
        return None

    try:
        # Construct SciHub URL
        scihub_url = f"{scihub_mirror}/{doi}"

        # Get SciHub page
        headers = {
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'
        }
        response = requests.get(scihub_url, headers=headers, timeout=15)
        response.raise_for_status()

        # Find PDF link in page
        # SciHub typically embeds PDF or provides download button
        pdf_match = re.search(r'(https?://[^"\']+\.pdf[^"\']*)', response.text)
        if pdf_match:
            pdf_url = pdf_match.group(1)

            title = article.get('title', 'article')
            filename = sanitize_filename(f"{title[:100]}.pdf")
            output_path = os.path.join(output_dir, filename)

            if download_pdf_from_url(pdf_url, output_path):
                return output_path

    except Exception:
        pass

    return None


def download_article_pdf(article: Dict, use_scihub: bool = False) -> Tuple[bool, str]:
    """
    Download PDF for an article, trying multiple sources.

    Priority order:
    1. PubMed Central (open access)
    2. arXiv (preprints)
    3. DOI resolution (Unpaywall)
    4. SciHub (if enabled and configured)

    Args:
        article: Article dictionary
        use_scihub: Whether to try SciHub as fallback

    Returns:
        Tuple of (success: bool, message: str)
    """
    ensure_pdf_directory()

    title = article.get('title', 'Unknown')
    source = article.get('source', 'Unknown')

    # Create source-specific subdirectory
    source_dir = os.path.join(PDF_DIR, sanitize_filename(source))
    os.makedirs(source_dir, exist_ok=True)

    # Try PMC first (PubMed and Europe PMC articles, or any with a PMC ID)
    result = try_pmc_download(article, source_dir)
    if result:
        return True, f"Downloaded from PMC: {result}"

    # Try arXiv
    result = try_arxiv_download(article, source_dir)
    if result:
        return True, f"Downloaded from arXiv: {result}"

    # Try DOI resolution / Unpaywall
    result = try_doi_resolution(article, source_dir)
    if result:
        return True, f"Downloaded (open access): {result}"

    # Try SciHub as last resort (if enabled)
    if use_scihub:
        result = try_scihub_download(article, source_dir)
        if result:
            return True, f"Downloaded via SciHub: {result}"

    return False, f"✗ PDF not available: {title[:60]}..."


def download_multiple_pdfs(articles: List[Dict], article_numbers: List[int] = None,
                          use_scihub: bool = False) -> Dict[str, any]:
    """
    Download PDFs for multiple articles.

    Args:
        articles: List of article dictionaries
        article_numbers: Optional list of specific article numbers to download (1-indexed)
        use_scihub: Whether to try SciHub as fallback

    Returns:
        Dictionary with download statistics
    """
    # Determine which articles to download
    if article_numbers:
        to_download = []
        for num in article_numbers:
            if 1 <= num <= len(articles):
                to_download.append(articles[num - 1])
            else:
                print(f"Warning: Article #{num} is out of range")
    else:
        to_download = articles

    if not to_download:
        return {'success': 0, 'failed': 0, 'total': 0}

    print(f"\n📥 Downloading {len(to_download)} PDF(s)...")
    if use_scihub:
        scihub_mirror = get_scihub_mirror()
        if scihub_mirror:
            print(f"   Using SciHub mirror: {scihub_mirror}")
        else:
            print("   SciHub not configured, will skip SciHub downloads")
            print("   Configure with: lixplore --set-scihub-mirror <url>")

    print("")

    success_count = 0
    failed_count = 0

    for i, article in enumerate(to_download, 1):
        print(f"[{i}/{len(to_download)}] ", end="", flush=True)
        success, message = download_article_pdf(article, use_scihub)

        if success:
            print(message)
            success_count += 1
        else:
            print(message)
            failed_count += 1

    print(f"\nDownload Summary: {success_count} successful, {failed_count} failed")
    print(f"PDFs saved to: {PDF_DIR}")

    return {
        'success': success_count,
        'failed': failed_count,
        'total': len(to_download)
    }


def get_pdf_link(article: Dict) -> Optional[str]:
    """
    Get PDF link for an article without downloading.
    Tries multiple sources in priority order:
    1. PMC (PubMed Central)
    2. arXiv
    3. Unpaywall (open access)

    Args:
        article: Article dictionary with metadata

    Returns:
        PDF URL if available, None otherwise
    """
    # Try PMC first
    pmcid = get_pmcid(article)
    if pmcid:
        pdf_url = pmc_open_data_pdf_url(pmcid)
        if pdf_url:
            return pdf_url

    # Try arXiv
    arxiv_id = article.get('arxiv_id')
    if not arxiv_id:
        # From the URL: arxiv.org/abs/2306.04338v1, /pdf/2306.04338, /abs/hep-th/9901001
        match = re.search(r'arxiv\.org/(?:abs|pdf)/([a-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})',
                          str(article.get('url') or ''))
        if match:
            arxiv_id = match.group(1)

    if arxiv_id:
        # Remove version suffix for PDF URL (e.g., 2306.04338v1 -> 2306.04338)
        arxiv_id_clean = re.sub(r'v\d+$', '', arxiv_id)
        return f"https://arxiv.org/pdf/{arxiv_id_clean}.pdf"

    # Try Unpaywall (DOI-based)
    doi = article.get('doi')
    if doi:
        try:
            pdf_url = _unpaywall_pdf_url(doi, timeout=5)
            if pdf_url:
                return pdf_url
        except Exception:
            pass

    return None


def _safe_pdf_link(article: Dict) -> Optional[str]:
    try:
        return get_pdf_link(article)
    except Exception:  # one odd record must not lose the other links
        return None


def get_pdf_links_batch(articles: List[Dict]) -> Dict[int, str]:
    """PDF links for several articles, looked up a few at a time. Returns {index: url}."""
    from concurrent.futures import ThreadPoolExecutor
    # Three at once keeps within NCBI's limit of 3 requests a second without an API key
    with ThreadPoolExecutor(max_workers=3) as pool:
        urls = list(pool.map(_safe_pdf_link, articles))
    return {i: url for i, url in enumerate(urls) if url}


if __name__ == "__main__":
    # Test PDF downloader
    test_article = {
        'title': 'Test Article',
        'doi': '10.1038/nature12345',
        'source': 'PubMed'
    }

    success, msg = download_article_pdf(test_article, use_scihub=False)
    print(msg)
