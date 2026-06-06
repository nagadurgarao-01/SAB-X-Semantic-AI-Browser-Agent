import json
import logging
import re
from typing import Optional, Dict, List, Any
from dataclasses import dataclass, field

import requests

logger = logging.getLogger("APILayer")


@dataclass
class InterceptedRequest:
    """Represents a captured background network request."""
    url: str
    method: str
    resource_type: str
    headers: Dict[str, str] = field(default_factory=dict)
    post_data: Optional[str] = None
    response_status: Optional[int] = None
    response_body: Optional[str] = None


class APILayer:
    """
    SAB-X Hybrid API Layer.
    Analyzes intercepted background network requests and attempts to bypass the
    visual DOM interaction by calling backend APIs directly when a match is found
    for the current sub-task.
    """

    # URL patterns that are clearly NOT useful data APIs
    NOISE_PATTERNS = [
        r'\.(css|js|png|jpg|jpeg|gif|svg|ico|woff2?|ttf|eot)(\?|$)',
        r'google-analytics\.com',
        r'googletagmanager\.com',
        r'doubleclick\.net',
        r'facebook\.com/tr',
        r'cdn\.',
        r'fonts\.googleapis\.com',
    ]

    def __init__(self):
        self.session = requests.Session()
        self._noise_re = [re.compile(p, re.IGNORECASE) for p in self.NOISE_PATTERNS]

    def _is_noise(self, url: str) -> bool:
        """Returns True if the URL is a static asset or tracking pixel — not a data API."""
        return any(pattern.search(url) for pattern in self._noise_re)

    def filter_api_requests(self, intercepted: List[InterceptedRequest]) -> List[InterceptedRequest]:
        """Filters intercepted requests down to likely data API calls."""
        apis = []
        for req in intercepted:
            # Keep XHR/Fetch and skip noise
            if req.resource_type not in ('xhr', 'fetch'):
                continue
            if self._is_noise(req.url):
                continue
            # Only keep requests that got successful JSON responses
            if req.response_status and 200 <= req.response_status < 400:
                apis.append(req)
        return apis

    def find_shortcut(self, sub_task: str, intercepted: List[InterceptedRequest]) -> Optional[InterceptedRequest]:
        """
        Analyzes filtered API requests to see if any endpoint semantically matches
        the current sub-task. Uses keyword matching heuristics.
        Returns the best matching InterceptedRequest or None.
        """
        apis = self.filter_api_requests(intercepted)
        if not apis:
            return None

        # Extract keywords from the sub-task description
        keywords = set(re.findall(r'[a-zA-Z]{3,}', sub_task.lower()))
        # Remove very common words
        keywords -= {'the', 'and', 'for', 'from', 'with', 'into', 'that', 'this',
                      'are', 'was', 'will', 'can', 'has', 'have', 'been'}

        best_match = None
        best_score = 0

        for api in apis:
            url_lower = api.url.lower()
            body_lower = (api.response_body or "").lower()[:500]

            score = sum(1 for kw in keywords if kw in url_lower or kw in body_lower)

            if score > best_score:
                best_score = score
                best_match = api

        if best_score >= 2:
            logger.info(f"API SHORTCUT FOUND (score={best_score}): {best_match.method} {best_match.url}")
            return best_match

        return None

    def execute_direct_call(self, api: InterceptedRequest, cookies: Dict[str, str]) -> Optional[Dict[str, Any]]:
        """
        Replays an intercepted API call directly using the requests library,
        injecting the browser's session cookies for authentication.
        Returns the parsed JSON response or None on failure.
        """
        try:
            # Merge browser cookies into our session
            self.session.cookies.update(cookies)

            # Copy relevant headers (skip browser-internal ones)
            headers = {}
            for key, value in api.headers.items():
                if key.lower() not in ('host', 'connection', 'content-length',
                                        'sec-ch-ua', 'sec-fetch-site', 'sec-fetch-mode'):
                    headers[key] = value

            if api.method.upper() == 'GET':
                resp = self.session.get(api.url, headers=headers, timeout=10)
            elif api.method.upper() == 'POST':
                headers['Content-Type'] = headers.get('Content-Type', 'application/json')
                resp = self.session.post(api.url, headers=headers, data=api.post_data, timeout=10)
            else:
                logger.warning(f"Unsupported HTTP method for direct call: {api.method}")
                return None

            resp.raise_for_status()
            return resp.json()

        except requests.RequestException as e:
            logger.error(f"Direct API call failed: {e}")
            return None
        except json.JSONDecodeError:
            logger.error("Direct API call returned non-JSON response.")
            return None
