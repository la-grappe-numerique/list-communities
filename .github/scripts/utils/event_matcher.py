from datetime import datetime
import re
import unicodedata
from typing import Dict, List
from zoneinfo import ZoneInfo

class EventMatcher:
    """Utility class for matching and comparing events"""

    def normalize_url(url: str) -> str:
        """Normalize URL by removing Meetup language prefix and query, and trailing slashes"""
        # Remove language code (e.g., /fr-FR/ or /fr-fr/)
        url = re.sub(r'meetup\.com/[a-zA-Z]{2}-[a-zA-Z]{2}/', 'meetup.com/', url)
        # On a Meetup event page, the query only holds tracking; elsewhere it may identify the event
        if re.match(r'https?://(www\.)?meetup\.com/[^/?#]+/events/[^/?#]+', url, re.IGNORECASE):
            url = url.split('?', 1)[0]
        # Remove trailing slash
        url = url.rstrip('/')
        return url

    @staticmethod
    def normalize_location(location: str) -> str:
        """
        Normalize location string to help with comparison.
        Removes spaces, makes lowercase, and removes common variations.
        """
        if not location:
            return ""
        
        # Convert to lowercase and remove extra spaces
        normalized = re.sub(r'\s+', ' ', location.lower().strip())
        
        # Remove common address parts that might be written differently
        normalized = re.sub(r'\b(rue|avenue|av|boulevard|bd|place|pl)\b', '', normalized)
        
        # Remove postal codes
        normalized = re.sub(r'\b\d{5}\b', '', normalized)
        
        # Remove common separators
        normalized = re.sub(r'[,.-]', ' ', normalized)
        
        # Remove extra spaces and return
        return re.sub(r'\s+', ' ', normalized).strip()

    @staticmethod
    def compare_titles(title1: str, title2: str) -> float:
        """
        Compare two titles and return similarity score (0 to 1)
        """
        # Simple word set comparison for titles
        words1 = set(re.findall(r'\w+', title1.lower()))
        words2 = set(re.findall(r'\w+', title2.lower()))
        return len(words1.intersection(words2)) / max(len(words1), len(words2))

    @staticmethod
    def start_time(event: Dict) -> datetime:
        """Start of an event. Dates added manually have no timezone: they are in French time."""
        date = datetime.fromisoformat(event['date'])
        return date if date.tzinfo else date.replace(tzinfo=ZoneInfo('Europe/Paris'))

    @staticmethod
    def has_timezone(event: Dict) -> bool:
        """Events from Meetup have a timezone, events added manually usually have none"""
        try:
            return datetime.fromisoformat(event['date']).tzinfo is not None
        except (KeyError, TypeError, ValueError):
            return False

    @staticmethod
    def words(text: str) -> set:
        """Words of a text, whatever the case and the accents ("C++" and "C#" are words)"""
        text = unicodedata.normalize('NFKD', text.lower())
        return set(re.findall(r'\bc(?:\+\+|#)|\w+', re.sub(r'[\u0300-\u036f]', '', text)))

    @classmethod
    def same_address(cls, location1: str, location2: str) -> bool:
        """Same street number and same street, even if each location has words of its own ("Le Node", the city)"""
        numbers, streets = [], []
        for location in (location1, location2):
            numbers.append(set(re.findall(r'\b[1-9]\d{0,3}\b', location)))
            # The street goes from its number to the city, the postal code or a detail; short words say nothing
            street = re.search(r'\b([1-9]\d{0,3})\s+([^\W\d].*?)(?=[,·(\d]| - | à |$)', location)
            if not street:
                return False
            streets.append((street[1], {word for word in cls.words(street[2]) if len(word) > 3}))
        (number1, street1), (number2, street2) = streets
        ignored = {'allee', 'avenue', 'boulevard', 'chemin', 'cours', 'impasse', 'place', 'quai', 'route', 'bordeaux'}
        return (
            number1 == number2
            and (numbers[0] <= numbers[1] or numbers[1] <= numbers[0])
            and (street1 <= street2 or street2 <= street1)
            and bool((street1 & street2) - ignored)
        )

    @classmethod
    def are_same_event(cls, event1: Dict, event2: Dict) -> bool:
        """
        Determine if two events are actually the same event based on multiple criteria.
        Returns True if events are considered the same.
        """
        # If URLs are same after normalization, it's definitely the same event
        if event1.get('url') and event2.get('url'):
            if cls.normalize_url(event1['url']) == cls.normalize_url(event2['url']):
                return True

        # Compare dates (must be the same instant)
        try:
            if cls.start_time(event1) != cls.start_time(event2):
                return False
        except (KeyError, TypeError, ValueError):
            return False

        # Compare locations (if both events have locations): one may be more detailed than the other
        place1 = cls.words(cls.normalize_location(event1.get('location')))
        place2 = cls.words(cls.normalize_location(event2.get('location')))
        written_differently = bool(place1 and place2) and not (place1 <= place2 or place2 <= place1)

        # Same for titles: a word of its own in each title ("level 1", "level 2") means two events
        title1 = cls.words(event1.get('title') or '')
        title2 = cls.words(event2.get('title') or '')
        if not title1 or not title2:
            return False
        # A number or a language in only one title ("session 2", "C" and "C++") also means two events
        if any(word in ('c', 'c++', 'c#') or re.search(r'\d', word) for word in title1 ^ title2):
            return False
        # Locations written differently: only with the same title, at the same address
        if written_differently and not (title1 == title2 and cls.same_address(event1['location'], event2['location'])):
            return False
        return (title1 <= title2 or title2 <= title1) and cls.compare_titles(' '.join(title1), ' '.join(title2)) > 0.7

    @classmethod
    def find_matching_event(cls, event: Dict, event_list: List[Dict]) -> Dict | None:
        """
        Search through a list of events and return the first matching event, if any.
        Returns None if no match is found.
        """
        for existing_event in event_list:
            if cls.are_same_event(event, existing_event):
                return existing_event
        return None

    @classmethod
    def merge_event_communities(cls, event1: Dict, event2: Dict) -> List[str]:
        """
        Merge communities from two events into a single sorted list.
        """
        communities1 = event1.get('communities', [event1.get('community')] if event1.get('community') else [])
        communities2 = event2.get('communities', [event2.get('community')] if event2.get('community') else [])
        
        # Combine and deduplicate
        all_communities = set(
            [c for c in communities1 if c is not None] +
            [c for c in communities2 if c is not None]
        )
        
        return sorted(list(all_communities))