import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime
from html import escape
from urllib.parse import urljoin
from xml.dom import minidom
from zoneinfo import ZoneInfo

import requests


class AnticlickbaitRSSGenerator:
    # Some sources use relative links, which belong to the original news site
    SOURCES = {
        'voetbalzone': ('Voetbalzone', 'https://www.voetbalzone.nl'),
        'soccernews': ('Soccernews', 'https://www.soccernews.nl'),
        'voetbalprimeur': ('VoetbalPrimeur', 'https://www.voetbalprimeur.nl'),
        'vi': ('VI', 'https://www.vi.nl'),
        'fcupdate': ('FCUpdate', 'https://www.fcupdate.nl'),
    }

    def __init__(self):
        self.base_url = "https://www.anticlickbait.nl/"
        self.timezone = ZoneInfo('Europe/Amsterdam')
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept-Language': 'nl-NL,nl;q=0.9,en;q=0.8',
        }

    def fetch_page(self):
        """Fetch the homepage, which embeds all recent articles"""
        try:
            response = requests.get(self.base_url, headers=self.headers, timeout=30)
            response.raise_for_status()
            response.encoding = 'utf-8'
            return response.text
        except requests.RequestException as e:
            print(f"Error fetching page: {e}")
            return None

    def parse_articles(self, html_content):
        """Extract the article list from the Next.js data embedded in the page"""
        # The data is split over several self.__next_f.push([1,"..."]) scripts,
        # each holding a chunk of the payload as a JSON string
        chunks = re.findall(
            r'self\.__next_f\.push\(\[1,(".*?")\]\)</script>', html_content, re.DOTALL
        )
        try:
            payload = ''.join(json.loads(chunk) for chunk in chunks)
            match = re.search(r'"items":(?=\[\{"href":)', payload)
            if not match:
                print("Could not find the article list in the page")
                return []
            items, _ = json.JSONDecoder().raw_decode(payload, match.end())
        except ValueError as e:
            print(f"Error parsing page data: {e}")
            return []

        articles = []
        seen = set()
        for item in items:
            article = self.extract_article_info(item)
            if article and article['link'] not in seen:
                seen.add(article['link'])
                articles.append(article)

        return sorted(articles, key=lambda article: article['date'], reverse=True)

    def extract_article_info(self, item):
        """Convert a single embedded item, or return None if it is unusable"""
        original_title = self.clean_text(item.get('original_title'))
        title = self.clean_text(item.get('new_title')) or original_title
        source = item.get('source') or ''
        source_name, source_url = self.SOURCES.get(source, (source, None))
        link = urljoin(source_url or '', item.get('href') or '')

        if not title or not link.startswith(('https://', 'http://')):
            print(f"Warning: skipping item without title or usable link: {item.get('href')}")
            return None

        try:
            date = datetime.strptime(
                f"{item.get('date')} {item.get('time')}", '%d-%m-%Y %H:%M'
            ).replace(tzinfo=self.timezone)
        except ValueError:
            print(f"Warning: skipping item with unknown date: {link}")
            return None

        return {
            'title': title,
            'original_title': original_title,
            'link': link,
            'source': source_name,
            'image': item.get('image') or '',
            'date': date,
        }

    @staticmethod
    def clean_text(text):
        """Collapse whitespace and drop control characters that are invalid in XML"""
        return ' '.join(re.sub(r'[\x00-\x1f\x7f]', ' ', text or '').split())

    def create_rss_feed(self, articles):
        """Create RSS feed from articles"""
        rss = ET.Element('rss', version='2.0')
        channel = ET.SubElement(rss, 'channel')

        # Add channel metadata
        ET.SubElement(channel, 'title').text = 'Anticlickbait.nl - Unofficial RSS Feed'
        ET.SubElement(channel, 'link').text = self.base_url
        ET.SubElement(channel, 'description').text = 'Voetbalnieuws met titels herschreven zonder clickbait'
        ET.SubElement(channel, 'language').text = 'nl-NL'
        ET.SubElement(channel, 'lastBuildDate').text = format_datetime(datetime.now(timezone.utc))
        ET.SubElement(channel, 'generator').text = 'Anticlickbait RSS Generator'

        # Add items
        for article in articles:
            description = ''
            if article['image'].startswith('https://'):
                description += f'<img src="{escape(article["image"])}" alt=""><br><br>'
            description += f'Originele titel: {escape(article["original_title"])}<br>'
            description += f'Bron: {escape(article["source"])}'

            item = ET.SubElement(channel, 'item')
            ET.SubElement(item, 'title').text = article['title']
            ET.SubElement(item, 'link').text = article['link']
            ET.SubElement(item, 'description').text = description
            ET.SubElement(item, 'pubDate').text = format_datetime(article['date'])
            ET.SubElement(item, 'guid', isPermaLink='true').text = article['link']
            ET.SubElement(item, 'category').text = article['source']

        # Pretty print XML
        xml_str = ET.tostring(rss, encoding='unicode')
        dom = minidom.parseString(xml_str)
        return dom.toprettyxml(indent='  ')

    def save_rss_feed(self, rss_content, filename='anticlickbait.xml'):
        """Save RSS feed to file"""
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(rss_content)
        print(f"RSS feed saved to {filename}")

    def generate_feed(self):
        """Main method to generate the RSS feed"""
        print("Fetching anticlickbait.nl...")
        html_content = self.fetch_page()

        if not html_content:
            print("Failed to fetch page")
            return None

        articles = self.parse_articles(html_content)

        if not articles:
            print("No articles found.")
            return None

        print(f"Found {len(articles)} articles")
        return self.create_rss_feed(articles)


# Main execution
if __name__ == "__main__":
    generator = AnticlickbaitRSSGenerator()
    rss_feed = generator.generate_feed()

    if rss_feed:
        generator.save_rss_feed(rss_feed)
        print("\nRSS feed generated successfully!")
