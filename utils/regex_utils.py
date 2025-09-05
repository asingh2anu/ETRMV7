import re
from typing import Dict, List

def extract_with_regex(text: str, patterns: Dict[str, List[str]]) -> Dict[str, str]:
    results = {}
    for field, regex_list in patterns.items():
        for pattern in regex_list:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                results[field] = match.group(1).strip()
                break
    return results
