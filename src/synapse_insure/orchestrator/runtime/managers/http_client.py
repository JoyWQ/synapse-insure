import aiohttp
from typing import Dict, Any


class HTTPClient:
    """HTTP client abstraction for easy testing and replacement"""

    async def post(self, url: str, json: Dict, timeout: float = 30.0) -> Dict[str, Any]:
        """Send POST request"""
        async with aiohttp.ClientSession() as session:
            async with session.post(
                    url,
                    json=json,
                    timeout=aiohttp.ClientTimeout(total=timeout)
            ) as response:
                response.raise_for_status()
                return await response.json()

    async def get(self, url: str, timeout: float = 30.0) -> Dict[str, Any]:
        """Send GET request"""
        async with aiohttp.ClientSession() as session:
            async with session.get(
                    url,
                    timeout=aiohttp.ClientTimeout(total=timeout)
            ) as response:
                response.raise_for_status()
                return await response.json()