from pathlib import Path
import json
from datetime import datetime
from typing import List, Dict

import os,sys
current_dir = Path(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(str(current_dir))
from utils.event_matcher import EventMatcher

class GlobalEventsGenerator:
    """Generates a global events file by combining and merging all community events"""
    
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.output_file = root_dir / 'events.json'
        self.event_matcher = EventMatcher()

    def read_community_events(self, events_file: Path) -> List[Dict]:
        """Read events from a community's events file"""
        try:
            with open(events_file, 'r', encoding='utf-8') as f:
                events = json.load(f)
                print(f"\nRead {len(events)} events from {events_file}")
                for event in events:
                    print(f"- {event.get('title')} ({event.get('date')}) from {event.get('community')}")
                return events
        except Exception as e:
            print(f"Error reading events file {events_file}: {e}")
            return []

    def merge_events(self, events: List[Dict]) -> List[Dict]:
        """
        Merge events that are the same across different communities.
        Uses EventMatcher to detect same events even with different URLs.
        The version from Meetup is kept, an event added manually only completes it.
        """
        events = sorted(events, key=self.event_matcher.has_timezone, reverse=True)
        print(f"\nStarting merge process with {len(events)} total events")
        merged_events = []
        processed_events = set()  # Keep track of processed events by their index
        
        for i, event in enumerate(events):
            if i in processed_events:
                print(f"Skipping already processed event {i}: {event.get('title')}")
                continue
                
            current_event = event.copy()
            current_communities = set(event.get('communities', [event.get('community')] if event.get('community') else []))
            print(f"\nProcessing event {i}: {event.get('title')}")
            print(f"Initial communities: {current_communities}")
            
            # Look for matching events
            for j, other_event in enumerate(events[i+1:], start=i+1):
                if j not in processed_events and self.event_matcher.are_same_event(event, other_event):
                    print(f"  Found match! Event {i} matches with event {j}")
                    # Merge communities
                    other_communities = set(other_event.get('communities', [other_event.get('community')] if other_event.get('community') else []))
                    current_communities.update(other_communities)
                    processed_events.add(j)
                    print(f"  Updated communities after merge: {current_communities}")
                    
                    # Keep the most complete information, but never replace the Meetup one with a manual one
                    same_origin = self.event_matcher.has_timezone(event) == self.event_matcher.has_timezone(other_event)
                    for key in ('description', 'location'):
                        known, other = current_event.get(key) or '', other_event.get(key) or ''
                        if len(other) > len(known) and (same_origin or not known):
                            current_event[key] = other
                            print(f"  Updated {key} from matching event")

            # Update communities in the merged event
            current_event['communities'] = sorted(list(current_communities))
            if 'community' in current_event:
                del current_event['community']
            
            print(f"Adding merged event: {current_event.get('title')} with communities {current_event.get('communities')}")
            merged_events.append(current_event)
            processed_events.add(i)

        # Sort by date
        merged_events.sort(key=lambda x: x['date'], reverse=True)
        print(f"\nFinished merging: {len(merged_events)} events after merge")
        return merged_events

    def generate_global_events(self):
        """Generate global events file by combining and merging all community events"""
        all_events = []

        # Collect all events from communities
        print("\nCollecting events from all communities:")
        for community_dir in self.root_dir.iterdir():
            if community_dir.is_dir() and not community_dir.name.startswith('.'):
                print(f"\nProcessing community directory: {community_dir}")
                events_file = community_dir / 'events.json'
                if events_file.exists():
                    events = self.read_community_events(events_file)
                    print(f"Found {len(events)} events in {community_dir}")
                    all_events.extend(events)
                else:
                    print(f"No events.json found in {community_dir}")

        print(f"\nTotal events collected before merge: {len(all_events)}")
        
        # Merge duplicate events
        merged_events = self.merge_events(all_events)

        # Write the combined events to the global file
        with open(self.output_file, 'w', encoding='utf-8') as f:
            json.dump(merged_events, f, indent=2, ensure_ascii=False)
        
        original_count = len(all_events)
        merged_count = len(merged_events)
        print(f"\nFinal statistics:")
        print(f"- Original events: {original_count}")
        print(f"- Merged events: {merged_count}")
        print(f"- Duplicates merged: {original_count - merged_count}")
        
        print("\nEvents in final global file:")
        for event in merged_events:
            print(f"- {event.get('title')} ({event.get('date')}) - Communities: {event.get('communities')}")

def main():
    root_dir = Path('.')
    generator = GlobalEventsGenerator(root_dir)
    generator.generate_global_events()

if __name__ == "__main__":
    main()