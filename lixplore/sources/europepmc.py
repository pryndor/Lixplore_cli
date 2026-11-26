#!/usr/bin/env python3

"""
Europe PMC API connector for Lixplore CLI
API Documentation: https://europepmc.org/RestfulWebService
No authentication required
"""

from typing import List, Dict, Optional
from datetime import date

# Total matches the API reported for the last date-bounded search (alerts use
# it to say how many papers were published, beyond the ones fetched)
last_total: Optional[int] = None
import html
import re
import requests


def _strip_tags(text: str) -> str:
    """Turn Europe PMC's HTML abstract into plain text."""
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(html.unescape(text).split())


class EuropePMCSource:
    """
    Europe PMC search source for life sciences literature
    """

    def __init__(self):
        self.base_url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

    def search(self, query: str, max_results: int = 10, since: Optional[date] = None) -> List[Dict]:
        global last_total
        last_total = None
        results = []
        try:
            params = {
                "query": query,
                "pageSize": max_results,
                "format": "json",
                # The default "lite" result type has no abstracts
                "resultType": "core",
            }
            if since:
                # First index date = when Europe PMC first saw the record
                params["query"] = f"({query}) AND FIRST_IDATE:[{since:%Y-%m-%d} TO {date.today():%Y-%m-%d}]"
                params["sort"] = "FIRST_IDATE_D desc"

            response = requests.get(self.base_url, params=params, timeout=10)
            response.raise_for_status()

            data = response.json()
            items = data.get("resultList", {}).get("result", [])
            if since:
                last_total = data.get("hitCount")

            for item in items:
                article_data = self.parse_article(item)
                results.append(article_data)

        except requests.exceptions.RequestException as e:
            print(f"[EuropePMC Error] {e}")
        except Exception as e:
            print(f"[EuropePMC Error] {e}")

        return results

    def parse_article(self, item: Dict) -> Dict:
        # Title
        title = item.get("title", "")

        # Authors
        authors_list = []
        author_string = item.get("authorString", "")
        if author_string:
            # Europe PMC provides authors as a comma-separated string
            authors_list = [a.strip() for a in author_string.split(",")]

        # Abstract
        abstract = _strip_tags(item.get("abstractText") or item.get("abstract") or "")

        # Journal ("core" results nest it under journalInfo)
        journal = (item.get("journalTitle")
                   or ((item.get("journalInfo") or {}).get("journal") or {}).get("title")
                   or "")

        # Year
        year = str(item.get("pubYear", ""))

        # DOI
        doi = item.get("doi", "")

        # URL
        url = ""
        pmid = item.get("pmid", "")
        pmcid = item.get("pmcid", "")

        if pmcid:
            url = f"https://europepmc.org/article/PMC/{pmcid}"
        elif pmid:
            url = f"https://europepmc.org/article/MED/{pmid}"
        elif doi:
            url = f"https://doi.org/{doi}"

        return {
            "title": title,
            "authors": authors_list,
            "abstract": abstract,
            "journal": journal,
            "year": year,
            "doi": doi,
            "url": url,
            "source": "europepmc"
        }


# Wrapper function for dispatcher
def search(query: str, max_results: int = 10, since: Optional[date] = None) -> List[Dict]:
    return EuropePMCSource().search(query, max_results, since)
