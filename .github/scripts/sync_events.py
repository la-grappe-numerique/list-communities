import json
import sys
from pathlib import Path
from datetime import datetime
import re
import time
import requests
from dataclasses import dataclass
from typing import List, Optional, Dict, Tuple
import pytz
from teemup import parse as teemup_parse

import os
current_dir = Path(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(str(current_dir))
from utils.event_matcher import EventMatcher

@dataclass
class EventVenue:
    """Represents a venue location"""
    name: str
    address: str
    city: str
    country: str

@dataclass
class Event:
    """Represents a single event with all its details"""
    title: str
    date: datetime
    url: str
    description: str
    community: str
    venue: Optional[EventVenue] = None
    is_online: bool = False

class EventSourceParser:
    """Handles parsing of event source configuration files"""

    @staticmethod
    def parse_source_file(file_path: Path, community_name: str) -> Optional[Dict]:
        """Parse a community's events_src.json file"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return {
                    'type': data.get('type'),
                    'url': data.get('url'),
                    'community': community_name,
                }
        except Exception as e:
            print(f"Error parsing source file {file_path}: {e}")
            return None

class MeetupTeemupReader:
    """Handles reading events from Meetup using teemup HTML parsing"""

    def __init__(self):
        # Timezone for France, used if no specific timezone is provided
        self.default_timezone = pytz.timezone('Europe/Paris')

    @staticmethod
    def clean_description(description: str) -> str:
        """Clean up description text"""
        if not description:
            return ""
        # Remove excessive whitespace
        text = re.sub(r'\n\s*\n', '\n\n', description)
        return text.strip()

    def fetch_meetup_html(self, url: str) -> Optional[bytes]:
        """Fetch HTML content from Meetup page using requests with proper headers"""
        # Normalize URL - remove language prefix if present for more consistent access
        url = re.sub(r'meetup\.com/[a-z]{2}-[A-Z]{2}/', 'meetup.com/', url)

        # Ensure URL ends with slash for better parsing
        if not url.endswith('/'):
            url = url + '/'

        # Comprehensive headers to mimic a real browser
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9,fr;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Cache-Control': 'max-age=0',
        }

        try:
            session = requests.Session()
            response = session.get(url, headers=headers, timeout=30, allow_redirects=True)
            response.raise_for_status()
            return response.content
        except requests.exceptions.RequestException as e:
            print(f"Error fetching Meetup page {url}: {e}")
            return None

    @staticmethod
    def withdrawal_limit(html: bytes, events: List[Event]) -> Optional[datetime]:
        """
        Date before which an upcoming event missing from the page has been withdrawn from Meetup.
        The page only lists the next few events, with their total count:
        - full list: no limit (datetime.max)
        - truncated list: date of the last listed event
        - any doubt about the page: None, nothing can be said to be withdrawn
        """
        try:
            data = re.search(rb'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL).group(1)
            state = json.loads(data)['props']['pageProps']['__APOLLO_STATE__']
            [group_ref] = [value['__ref'] for key, value in state['ROOT_QUERY'].items()
                           if key.startswith('groupByUrlname')]
            [upcoming] = [value for key, value in state[group_ref].items()
                          if key.startswith('events(') and '"status":["ACTIVE"]' in key and '"sort":"ASC"' in key]
            # Every listed event must have been read, otherwise it would look withdrawn
            dates_by_url = {event.url: event.date for event in events}
            listed_dates = [dates_by_url[state[edge['node']['__ref']]['eventUrl']] for edge in upcoming['edges']]
            if upcoming['totalCount'] == len(listed_dates):
                return datetime.max.replace(tzinfo=pytz.utc)
            if upcoming['totalCount'] > len(listed_dates):
                return max(listed_dates)
            raise ValueError("fewer events announced than listed")
        except Exception as e:
            print(f"List of upcoming events not fully understood, no event will be removed: {e!r}")
            return None

    def get_events(self, url: str, community: str) -> Optional[Tuple[List[Event], Optional[datetime]]]:
        """
        Fetch events from Meetup, with their withdrawal limit (see withdrawal_limit).
        None: page not read; empty list: page read, no event.
        """
        print(f"Fetching events for {community} from {url}")

        html = self.fetch_meetup_html(url)
        if html is None:
            return None

        try:
            events_data = teemup_parse(html)
            print(f"Found {len(events_data)} events for {community}")
        except Exception as e:
            print(f"Error parsing Meetup HTML for {community}: {e}")
            return None

        events = []
        for event_data in events_data:
            try:
                # Parse venue if available
                venue = None
                is_online = False

                if 'venue' in event_data and event_data['venue']:
                    v = event_data['venue']
                    venue = EventVenue(
                        name=v.get('name', ''),
                        address=v.get('address', ''),
                        city=v.get('city', ''),
                        country=v.get('country', '')
                    )
                else:
                    # If no venue, assume it might be online
                    is_online = True

                # Parse start time - teemup returns datetime objects
                starts_at = event_data.get('starts_at')
                if starts_at is None:
                    print(f"Skipping event without start time: {event_data.get('title', 'Unknown')}")
                    continue

                # Ensure datetime has timezone info
                if starts_at.tzinfo is None:
                    starts_at = self.default_timezone.localize(starts_at)

                event = Event(
                    title=event_data.get('title', ''),
                    date=starts_at,
                    url=event_data.get('url', ''),
                    description=self.clean_description(event_data.get('description', '')),
                    community=community,
                    venue=venue,
                    is_online=is_online
                )
                events.append(event)

                # Debug log
                print(f"  - {event.title} ({starts_at.strftime('%Y-%m-%d %H:%M')})")

            except Exception as e:
                print(f"Error parsing event data: {e}")
                continue

        return events, self.withdrawal_limit(html, events)

class CommunityEventManager:
    """Manages event synchronization for individual communities"""

    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.reader = MeetupTeemupReader()
        self.unreadable_files: List[Path] = []
        self.pages_read = 0
        self.pages_failed = 0

    def process_community_folder(self, folder_path: Path):
        """Process a single community folder and update its events"""
        community_name = folder_path.name
        source_file = folder_path / 'events_src.json'
        events_file = folder_path / 'events.json'

        if not source_file.exists():
            return

        source = EventSourceParser.parse_source_file(source_file, community_name)
        if not source or source['type'] != 'meetup':
            return

        # Read the history first: an unreadable file must never be overwritten
        try:
            existing_events = self.read_existing_events(events_file)
        except (OSError, ValueError) as e:
            print(f"Error reading existing events from {events_file}, file left untouched: {e}")
            self.unreadable_files.append(events_file)
            return

        page = self.reader.get_events(source['url'], community_name)
        if page is None:
            self.pages_failed += 1
            return
        new_events, limit = page
        self.pages_read += 1

        kept_events = [event for event in existing_events if not self.is_withdrawn(event, new_events, limit)]
        for event in existing_events:
            if event not in kept_events:
                print(f"Removed from Meetup: {event.get('title', '')} ({event['date']})")

        # Merge with existing events to preserve manually added events
        merged_events = self.merge_events(kept_events, new_events)
        if len(merged_events) != len(existing_events) or any(event not in existing_events for event in merged_events):
            self.write_events(events_file, merged_events)
            print(f"Updated events for {community_name}: {len(new_events)} from Meetup, {len(merged_events)} total")
        else:
            print(f"Nothing to change for {community_name}")

    @staticmethod
    def is_written_by_robot(event: Dict) -> bool:
        """
        Tell whether a saved event was written by this script. If in doubt: False.
        It always writes a timezone, and a venue or is_online: otherwise the event was added manually.
        """
        if not re.search(r'meetup\.com/.+/events/\w', str(event.get('url'))):
            return False
        if not event.get('venue') and not event.get('is_online'):
            return False
        return EventMatcher.has_timezone(event)

    @classmethod
    def is_withdrawn(cls, event: Dict, new_events: List[Event], limit: Optional[datetime]) -> bool:
        """Tell whether a saved event is an upcoming Meetup event withdrawn from the page. If in doubt: False."""
        if limit is None or event.get('url') in {new_event.url for new_event in new_events}:
            return False
        return cls.is_written_by_robot(event) and datetime.now(pytz.utc) < datetime.fromisoformat(event['date']) < limit

    def read_existing_events(self, file_path: Path) -> List[Dict]:
        """Read existing events from JSON file. Raises OSError or ValueError if it is unreadable."""
        if not file_path.exists():
            return []
        with open(file_path, 'r', encoding='utf-8') as f:
            events = json.load(f)
        if not isinstance(events, list) or not all(isinstance(event, dict) for event in events):
            raise ValueError("content is not a list of events")
        return events

    def merge_events(self, existing: List[Dict], new_events: List[Event]) -> List[Dict]:
        """
        Merge existing events with new events from Meetup.
        - Existing events which are not on Meetup are kept exactly as they are (history, manually added events)
        - For the others the Meetup version is kept, completed with what only the existing one knows
        """
        meetup_events = [self.format_event(event) for event in new_events]
        preserved_events = []
        for event in existing:
            meetup_event = self.find_on_meetup(event, meetup_events)
            if meetup_event is None:
                preserved_events.append(event)
            else:
                self.complete(meetup_event, event)
        return preserved_events + meetup_events

    @classmethod
    def find_on_meetup(cls, event: Dict, meetup_events: List[Dict]) -> Optional[Dict]:
        """Find the Meetup version of a saved event: same page or, if it was added manually, same event"""
        page = EventMatcher.normalize_url(event.get('url') or '')
        for meetup_event in meetup_events:
            if page and EventMatcher.normalize_url(meetup_event['url']) == page:
                return meetup_event
        if cls.is_written_by_robot(event):
            return None
        return EventMatcher.find_matching_event(event, meetup_events)

    @classmethod
    def complete(cls, meetup_event: Dict, event: Dict):
        """Add to a Meetup event what it lacks and the saved event has, except a former Meetup venue"""
        venue = event.get('venue')
        for key, value in event.items():
            if key == 'venue' or (key == 'location' and venue and value == cls.venue_location(venue)):
                continue
            if value not in (None, '') and meetup_event.get(key) in (None, ''):
                meetup_event[key] = value

    @staticmethod
    def venue_location(venue: Dict) -> str:
        """Location string of a venue"""
        return ", ".join(part for part in (venue.get('address'), venue.get('city')) if part)

    @classmethod
    def format_event(cls, event: Event) -> Dict:
        event_dict = {
            'title': event.title,
            'date': event.date.isoformat(),
            'url': event.url,
            'description': event.description,
            'community': event.community,
            'is_online': event.is_online
        }

        if event.venue:
            event_dict['venue'] = {
                'name': event.venue.name,
                'address': event.venue.address,
                'city': event.venue.city,
                'country': event.venue.country
            }
            location = cls.venue_location(event_dict['venue'])
            if location:
                event_dict['location'] = location

        return event_dict

    def write_events(self, file_path: Path, events: List[Dict]):
        """Write events to a JSON file with proper formatting"""
        formatted_events = sorted(events, key=lambda x: str(x.get('date') or ''), reverse=True)

        # Encode everything before opening the file: a failure must not leave it truncated
        content = json.dumps(formatted_events, indent=2, ensure_ascii=False).encode('utf-8')
        file_path.write_bytes(content)

    def process_all_communities(self) -> bool:
        """Process all community folders in the root directory. Returns False if the sync failed."""
        communities = [
            item for item in self.root_dir.iterdir()
            if item.is_dir() and not item.name.startswith('.')
        ]

        total = len(communities)
        processed = 0

        for item in communities:
            self.process_community_folder(item)
            processed += 1

            # Add delay between requests to avoid rate limiting
            if processed < total:
                time.sleep(2)  # 2 seconds between each community

        print(f"\nSync complete: processed {processed} communities")

        no_page_read = self.pages_failed > 0 and self.pages_read == 0
        if self.unreadable_files:
            print(f"Error: {len(self.unreadable_files)} unreadable file(s), left untouched: "
                  + ", ".join(str(path) for path in self.unreadable_files))
        if no_page_read:
            print(f"Error: no Meetup page could be read ({self.pages_failed} failed)")
        return not self.unreadable_files and not no_page_read

def main():
    root_dir = Path('.')
    manager = CommunityEventManager(root_dir)
    if not manager.process_all_communities():
        sys.exit(1)

if __name__ == "__main__":
    main()