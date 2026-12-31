import pytz
from pathlib import Path
import json
from datetime import datetime
import locale
from collections import defaultdict
from typing import List, Dict, Optional
import re

import os,sys
current_dir = Path(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(str(current_dir))
from utils.event_matcher import EventMatcher
from utils.texte_sur import adresse, texte

class ReadmeUpdater:
    """Updates README files with event information"""
    
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.timezone = pytz.timezone('Europe/Paris')
        locale.setlocale(locale.LC_TIME, 'fr_FR.UTF-8')

    def read_events(self, events_file: Path) -> List[Dict]:
        """Read and parse events from JSON file"""
        try:
            with open(events_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error reading events file {events_file}: {e}")
            return []

    def format_date_for_display(self, date: datetime) -> str:
        """Format date for display in markdown with day name and month name"""
        # Format in French locale
        formatted = date.strftime('%A %d %B %Y à %H:%M')
        return formatted[0].upper() + formatted[1:]

    def parse_date(self, date_str: str) -> datetime:
        """Parse an ISO format date string to timezone-aware datetime"""
        date = datetime.fromisoformat(date_str)
        # If the date has no timezone, assume it's in French time
        if date.tzinfo is None:
            date = self.timezone.localize(date)
        return date

    def get_future_events(self, events: List[Dict]) -> List[Dict]:
        """Filter and sort future events"""
        now = datetime.now(self.timezone)
        future_events = [
            event for event in events
            if self.parse_date(event['date']) > now
        ]
        future_events.sort(key=lambda x: self.parse_date(x['date']))
        return future_events

    def get_past_events(self, events: List[Dict]) -> List[Dict]:
        """Filter and sort past events"""
        now = datetime.now(self.timezone)
        past_events = [
            event for event in events
            if self.parse_date(event['date']) <= now
        ]
        past_events.sort(key=lambda x: self.parse_date(x['date']), reverse=True)
        return past_events

    def format_event_row_community(self, event: Dict) -> str:
        """Format event for community README table"""
        date = self.parse_date(event['date'])
        formatted_date = self.format_date_for_display(date)
        location = event.get('location', 'Online' if event.get('is_online') else 'TBD')
        url = event['url']
        if url:
            url = adresse(url) or texte(url)
        return f"| {formatted_date} | {texte(event['title'])} | {texte(location)} | {url} |"

    def format_event_row_global(self, event: Dict) -> str:
        """Format event for global README table"""
        date = self.parse_date(event['date'])
        formatted_date = self.format_date_for_display(date)
        location = event.get('location', 'Online' if event.get('is_online') else 'TBD')
        
        community_cell = ' & '.join(
            self.format_community_link(name) for name in self.community_names(event)
        )

        title = texte(event['title'])
        url = event['url']
        if url:
            url = adresse(url, dans_un_lien=True)
        # An address which is not a web address gives no link
        event_cell = title if url is None and event['url'] else f"[{title}]({url})"

        return f"| {formatted_date} | {community_cell} | {event_cell} | {texte(location)} |"

    @staticmethod
    def community_names(event: Dict) -> List[str]:
        """Names of the communities of an event: primary first, then alphabetically.

        `communities` holds names, or {'name', 'primary'} entries; most events only have `community`.
        """
        communities = event.get('communities')
        if not communities:
            return [event.get('community', '')]
        primary_by_name = {}
        for community in communities:
            if isinstance(community, dict):
                name, primary = str(community['name']), bool(community.get('primary'))
            else:
                name, primary = str(community), False
            primary_by_name[name] = primary_by_name.get(name, False) or primary
        return sorted(primary_by_name, key=lambda name: (not primary_by_name[name], name))

    @staticmethod
    def have_same_page(event1: Dict, event2: Dict) -> bool:
        """Tell whether two events have the same web page, whatever its language"""
        url1, url2 = event1.get('url'), event2.get('url')
        return bool(url1 and url2) and EventMatcher.normalize_url(url1) == EventMatcher.normalize_url(url2)

    @staticmethod
    def have_same_place_and_title(event1: Dict, event2: Dict) -> bool:
        """Tell whether two events have the same known place and nearly the same title"""
        place1 = EventMatcher.normalize_location(event1.get('location'))
        place2 = EventMatcher.normalize_location(event2.get('location'))
        if not place1 or place1 != place2:
            return False
        title1, title2 = event1['title'], event2['title']
        if title1 == title2:
            return True
        # compare_titles needs at least one word
        return bool(re.search(r'\w', title1 + title2)) and EventMatcher.compare_titles(title1, title2) > 0.7

    def merge_shared_events(self, events_by_folder: Dict[str, List[Dict]]) -> List[Dict]:
        """Gather the copies of an event shared by several communities into one event.

        Copies come from different folders and start at the same time, with the same page, or the
        same place and title. Two events of one community are never merged.
        """
        groups = []  # each group: {folder: copy}, in reading order
        groups_by_date = defaultdict(list)
        for folder, events in events_by_folder.items():
            for event in events:
                names = set(self.community_names(event))
                same_date = groups_by_date[self.parse_date(event['date'])]
                candidates = [
                    group for group in same_date
                    if folder not in group
                    and len(names.union(*map(self.community_names, group.values()))) > 1
                ]
                group = next(
                    (group for is_same in (self.have_same_page, self.have_same_place_and_title)
                     for group in candidates
                     if any(is_same(event, copy) for copy in group.values())),
                    None
                )
                if group is None:
                    group = {}
                    groups.append(group)
                    same_date.append(group)
                group[folder] = event

        return [self.merge_copies(list(group.values())) for group in groups]

    @staticmethod
    def merge_copies(copies: List[Dict]) -> Dict:
        """One event for all its copies: the first one, completed, with every community"""
        if len(copies) == 1:
            return copies[0]
        merged = dict(copies[0])
        for key in ('url', 'location'):
            known = [copy[key] for copy in copies if copy.get(key)]
            if known:
                merged[key] = known[0]
        merged['communities'] = [
            community for copy in copies
            for community in copy.get('communities') or [copy.get('community')]
            if community
        ]
        return merged

    def format_community_link(self, community: str) -> str:
        """Link to a community folder, plain text if the name is not a folder name"""
        if re.fullmatch(r"[\w-]*", str(community)):
            return f"[{community}]({community}/)"
        return texte(community)

    def group_events_by_year(self, events: List[Dict]) -> Dict[int, List[Dict]]:
        """Group events by year"""
        past_events = self.get_past_events(events)
        events_by_year = defaultdict(list)
        for event in past_events:
            year = self.parse_date(event['date']).year
            events_by_year[year].append(event)
        
        return dict(sorted(events_by_year.items(), reverse=True))

    def update_community_readme(self, community_dir: Path, events: List[Dict]):
        """Update a community's README with its events"""
        readme_path = community_dir / 'README.md'

        # Prepare content sections
        content_parts = []

        # Upcoming events section
        future_events = self.get_future_events(events)
        if future_events:
            upcoming_section = [
                "## 📅 Upcoming Events",
                "",
                "| Date | Event | Location | Link |",
                "|------|--------|----------|------|",
                *[self.format_event_row_community(event) for event in future_events],
                ""
            ]
            content_parts.extend(upcoming_section)

        # Past events by year
        events_by_year = self.group_events_by_year(events)
        if events_by_year:
            content_parts.append("## 📆 Past Events\n")
            for year, year_events in events_by_year.items():
                year_section = [
                    "<details>",
                    f"<summary>{year}</summary>",
                    "",
                    "| Date | Event | Location | Link |",
                    "|------|--------|----------|------|",
                    *[self.format_event_row_community(event) for event in year_events],
                    "</details>",
                    ""
                ]
                content_parts.extend(year_section)

        # Join all content parts
        full_content = "\n".join(content_parts)

        # Read existing README if it exists
        if readme_path.exists():
            with open(readme_path, 'r', encoding='utf-8') as f:
                current_content = f.read()

            # Replace between markers or append
            marker_pattern = r"<!-- EVENTS:START -->.*<!-- EVENTS:END -->"
            if re.search(marker_pattern, current_content, re.DOTALL):
                new_content = re.sub(
                    marker_pattern,
                    lambda _: "<!-- EVENTS:START -->\n" + full_content + "<!-- EVENTS:END -->",
                    current_content,
                    flags=re.DOTALL
                )
            else:
                new_content = current_content + "\n<!-- EVENTS:START -->\n" + full_content + "<!-- EVENTS:END -->\n"
        else:
            # Create new README
            new_content = f"# {community_dir.name}\n\n<!-- EVENTS:START -->\n{full_content}<!-- EVENTS:END -->\n"

        # Write the updated content
        print(f"Update {readme_path} with {len(future_events)} future events")
        with open(readme_path, 'w', encoding='utf-8') as f:
            f.write(new_content)

    def update_global_readme(self, events: List[Dict]):
        """Update the global README with all upcoming events"""
        readme_path = self.root_dir / 'README.md'
        if not readme_path.exists():
            print("Global README does not exist.")
            return

        future_events = self.get_future_events(events)[:3]  # Only show next 3 events
        # Generate events table
        table_lines = [
            "| Date | Community(ies) | Event | Location |",
            "|------|------------|--------|-----------|",
            *[self.format_event_row_global(event) for event in future_events]
        ]
        events_table = "\n".join(table_lines)

        # Update README
        with open(readme_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # Replace content between markers
        pattern = r"<!-- ALL-EVENTS-LIST:START -->.*?<!-- ALL-EVENTS-LIST:END -->"
        new_content = re.sub(
            pattern,
            lambda _: "<!-- ALL-EVENTS-LIST:START -->\n" + events_table + "\n<!-- ALL-EVENTS-LIST:END -->",
            content,
            flags=re.DOTALL
        )

        print(f"Update global {readme_path} with {len(future_events)} events")
        with open(readme_path, 'w', encoding='utf-8') as f:
            f.write(new_content)

    def process_all(self):
        """Process all community directories and update READMEs"""
        for community_dir in self.root_dir.iterdir():
            if community_dir.is_dir() and not community_dir.name.startswith('.') and not community_dir.name in ['docs', 'template']:
                events_file = community_dir / 'events.json'
                if events_file.exists():
                    events = self.read_events(events_file)
                    try:
                        self.update_community_readme(community_dir, events)
                    except UnicodeDecodeError as e:
                        print(f"Error reading {community_dir / 'README.md'}, not in UTF-8, left as is: {e}")

        # Update global README
        events_by_folder = {}
        for community_dir in self.root_dir.iterdir():
            if community_dir.is_dir() and not community_dir.name.startswith('.'):
                events_file = community_dir / 'events.json'
                if events_file.exists():
                    events_by_folder[community_dir.name] = self.read_events(events_file)

        self.update_global_readme(self.merge_shared_events(events_by_folder))

def main():
    """Main script execution"""
    root_dir = Path('.')
    updater = ReadmeUpdater(root_dir)
    updater.process_all()

if __name__ == "__main__":
    main()
