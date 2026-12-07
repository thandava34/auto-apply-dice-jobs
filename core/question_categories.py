"""Display-only groups for the application question inbox."""
import re


def question_category(text):
    """Group similar questions without changing what the bot may answer."""
    label = str(text or '').lower()
    for name, pattern in (
        ('Pay & terms', r'\b(salary|hourly|annual|pay|rate|compensation|wage|c2c|w2)\b'),
        ('Work authorization', r'\b(visa|sponsor|citizen|authorization|authorized|work permit|immigration|clearance)\b'),
        ('Experience & skills', r'\b(years?|experience|proficiency|skill|expertise)\b'),
        ('Location & travel', r'\b(relocat|remote|hybrid|onsite|on-site|office|travel|location|zip code|commute)\w*'),
        ('Profiles & links', r'\b(linkedin|portfolio|github|website|profile)\b'),
    ):
        if re.search(pattern, label):
            return name
    return 'Other'
