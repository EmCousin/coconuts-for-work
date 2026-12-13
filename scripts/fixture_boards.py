#!/usr/bin/env python3
"""Bake the pages of the fixture of the tests that hold figures: the boards of Finance, Support and Product, and Revenue
by category. Write the same three boards as the sample pages of the review Mac.

    python3 scripts/fixture_boards.py

The three boards are `skills/coconut/references/board.html` with the data below, baked by `page_index.page` into
`exact/assets/fixture/pages` (`docs/exact.md`, "The fixture of the tests"). The same boards go to `review/pages` as an
agent writes them, with no frame of the viewer: the desk of the review Mac saves them with `coconuts page save`
(`docs/review-instance.md`), so App Review sees the pages of the screenshots. Every figure is made up, for a small shop
that does not exist. A figure that two pages show is computed once here, so the pages agree: a headline is the sum of
its own series, a change is that sum against the sum of the window before, and the categories of Finance are those of
Revenue by category. The series have no random
part, so a second run writes the same files.
"""
import json
import math
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from coconut import documents, page_index  # noqa: E402

PAGES = ROOT / 'exact/assets/fixture/pages'
REVIEW = ROOT / 'review/pages'
BOARD = (ROOT / 'skills/coconut/references/board.html').read_text()
END = date(2026, 11, 30)
UPDATED = '2026-11-30T12:00:00Z'
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


def series(base, swing, drift, phase=0.0, end=END, count=30):
    """`count` days that end at `end`: a base, a wave of a week and a slow drift."""
    out = []
    for i in range(count):
        wave = math.sin((i + phase) * 2 * math.pi / 7) * swing + math.sin((i + phase) * 0.9) * swing * 0.35
        out.append([(end - timedelta(days=count - 1 - i)).isoformat(), round(base + wave + drift * i)])
    return out


def total(points):
    return sum(value for _, value in points)


def change(now, before):
    """The pill of a hero: the sum of its series against the sum of the window before it."""
    part = (total(now) - total(before)) / total(before) * 100
    return f'{"+" if part >= 0 else "−"}{abs(part):.1f}%', part >= 0


def last_week(points):
    """The last seven days of a series as bars, each with the name of its day."""
    return [{'l': DAYS[date.fromisoformat(day).weekday()], 'v': value} for day, value in points[-7:]]


def bars(values, labels=DAYS, bad=None):
    return [{'l': label, 'v': value, **({'tone': 'bad'} if bad == i else {})}
            for i, (label, value) in enumerate(zip(labels, values))]


def shares(whole, parts):
    """`whole` split by the shares of `parts`, in tenths; the last part takes what the rounding left."""
    out = [round(whole * share, 1) for _, share in parts[:-1]]
    return [(name, value) for (name, _), value in zip(parts, out + [round(whole - sum(out), 1)])]


def hero(label, now, before, tone, unit):
    text, up = change(now, before)
    value = total(now)
    return {'kind': 'hero', 'label': label, 'wash': True, 'tone': tone, 'unit_of': unit,
            'value': f'${value / 1000:.1f}K' if unit == '$' else f'{value:,}',
            'delta': {'text': text, 'up': up, 'rise': up, 'label': 'vs the 30 days before'},
            'series': now, 'prev': before, 'series_name': 'This month', 'prev_name': 'The month before'}


BEFORE = END - timedelta(days=30)
SALES, SALES_BEFORE = series(5500, 520, 44), series(5350, 480, 30, 2.0, BEFORE)
ORDERS, ORDERS_BEFORE = series(68, 9, 0.62), series(68.9, 8, 0.4, 2.0, BEFORE)
TALKS, TALKS_BEFORE = series(15, 3.2, -0.09), series(16, 3.4, -0.02, 3.0, BEFORE)
ORDER, ORDER_BEFORE = total(SALES) / total(ORDERS), total(SALES_BEFORE) / total(ORDERS_BEFORE)
# The categories of the shop, in thousands of dollars: Finance shows them as a split bar and Revenue by category as a treemap.
CATEGORIES = shares(round(total(SALES) / 1000, 1), [('Courses', 0.341), ('Ebooks', 0.224), ('Memberships', 0.187),
                                                    ('Templates', 0.138), ('Presets', 0.11)])
WEEKS = ['Oct 12', 'Oct 19', 'Oct 26', 'Nov 2', 'Nov 9', 'Nov 16', 'Nov 23', 'Nov 30']
# The weeks that the month holds are sums of its days; the weeks before it are typed.
SALES_WEEKS = [36200, 38900, 37400, 39600] + [total(SALES[-28 + 7 * week:len(SALES) - 21 + 7 * week]) for week in range(4)]
TOPICS = [(name, round(total(TALKS) * share)) for name, share in
          [('Payouts', 0.335), ('Refunds', 0.252), ('Files', 0.187), ('Accounts', 0.141)]]
TOPICS.append(('Other', total(TALKS) - sum(count for _, count in TOPICS)))
CLOSED = [15, 16, 12, 17, 18, 8, 10]
SHIPPED = [14, 16, 12, 19, 17, 21, 20, 23]

FINANCE = {'key': 'grow', 'title': 'Grow', 'accent': 'green', 'tiles': [
    hero('Sales · 30 days', SALES, SALES_BEFORE, 'good', '$'),
    {'kind': 'stat', 'half': True, 'label': 'Orders', 'value': f'{total(ORDERS):,}', 'note': f'Yesterday: {ORDERS[-2][1]}',
     'bars': last_week(ORDERS), 'unit_of': ''},
    {'kind': 'stat', 'half': True, 'label': 'Average order', 'value': f'${ORDER:.2f}',
     'delta': {'text': f'{(ORDER - ORDER_BEFORE) / ORDER_BEFORE * 100:+.1f}%'.replace('-', '−'), 'up': ORDER >= ORDER_BEFORE, 'rise': ORDER >= ORDER_BEFORE},
     'note': f'Was ${ORDER_BEFORE:.2f}', 'bars': bars([round(sale / order, 1) for (_, sale), (_, order) in zip(SALES[-7:], ORDERS[-7:])],
                                                    [DAYS[date.fromisoformat(day).weekday()] for day, _ in SALES[-7:]])},
    {'kind': 'stat', 'half': True, 'label': 'Refunds', 'value': '$3.1K', 'tone': 'bad',
     'note': f'{3100 / total(SALES) * 100:.1f}% of sales', 'bars': bars([90, 140, 60, 110, 420, 80, 95], bad=4)},
    {'kind': 'stat', 'half': True, 'label': 'Paid out', 'value': f'${total(SALES) * 0.774 / 1000:.1f}K', 'note': 'Next payout: Friday',
     'bars': bars([31800, 33900, 35200, 36400, 37400], ['Oct 30', 'Nov 6', 'Nov 13', 'Nov 20', 'Nov 27'])},
    {'kind': 'stat', 'label': 'Sales by week', 'aside': '8 weeks', 'value': f'${SALES_WEEKS[-1] / 1000:.1f}K', 'note': 'This week',
     'tall': True, 'bars': bars(SALES_WEEKS, WEEKS)},
    {'kind': 'stat', 'label': 'Sales by category', 'aside': '30 days · $K', 'value': str(len(CATEGORIES)), 'unit': 'categories',
     'parts': [{'name': name, 'value': value} for name, value in CATEGORIES],
     'foot': [['Best seller ', 'The Studio Course'], ['New buyers ', '38%']]},
    {'kind': 'list', 'label': 'Risk reviews past SLA', 'aside': '1', 'tone': 'bad', 'rows': [
        {'title': 'Review the payout hold of northwind', 'detail': 'Juno · due yesterday', 'trail': '26 hr', 'mark': 'ring', 'urgent': True, 'late': True}]},
    {'kind': 'list', 'label': 'To do', 'rows': [
        {'title': 'Reconcile the November payout fees', 'detail': 'You · Nov 30', 'mark': 'ring', 'urgent': True},
        {'title': 'Send the Q4 tax summary to the accountant', 'detail': 'Priya · Nov 27', 'mark': 'ring'},
        {'title': 'Check the currency rates of the EU orders', 'detail': 'Leo · Nov 25', 'mark': 'ring'}]},
]}

SUPPORT = {'key': 'support', 'title': 'Support', 'accent': 'blue', 'tiles': [
    # Fewer conversations is the good direction here, so a fall is green.
    {**hero('Conversations · 30 days', TALKS, TALKS_BEFORE, 'calm', ''),
     'delta': {'text': change(TALKS, TALKS_BEFORE)[0], 'up': not change(TALKS, TALKS_BEFORE)[1], 'rise': change(TALKS, TALKS_BEFORE)[1],
               'label': 'vs the 30 days before'}},
    {'kind': 'stat', 'half': True, 'label': 'Open', 'value': '9', 'note': '2 unassigned', 'bars': bars([14, 12, 13, 11, 12, 10, 9]), 'unit_of': ''},
    {'kind': 'stat', 'half': True, 'label': 'Median resolution', 'value': '42', 'unit': 'min', 'note': '90th percentile 3.4 hr',
     'bars': bars([51, 48, 47, 45, 46, 43, 42]), 'unit_of': ''},
    {'kind': 'stat', 'half': True, 'label': 'Satisfaction', 'value': '4.7', 'unit': 'of 5', 'tone': 'good',
     'delta': {'text': '+0.2', 'up': True, 'rise': True}, 'note': '96 ratings', 'bars': bars([4.4, 4.5, 4.5, 4.6, 4.6, 4.7, 4.7]), 'unit_of': ''},
    {'kind': 'stat', 'half': True, 'label': 'First reply', 'value': '6', 'unit': 'min', 'note': 'Juno answers 71% alone',
     'bars': bars([9, 8, 8, 7, 7, 6, 6]), 'unit_of': ''},
    {'kind': 'stat', 'label': 'Closed by day', 'aside': '7 days', 'value': str(sum(CLOSED)), 'note': 'Maya closed 35', 'tall': True,
     'counts': True, 'even': True, 'unit_of': '', 'bars': bars(CLOSED)},
    {'kind': 'stat', 'label': 'By topic', 'aside': '30 days', 'value': str(len(TOPICS)), 'unit': 'topics',
     'parts': [{'name': name, 'value': count} for name, count in TOPICS],
     'foot': [['Busiest hour ', '10 AM'], ['Self-served ', '64%']]},
    {'kind': 'list', 'label': 'Conversations past SLA', 'aside': '1', 'tone': 'bad', 'rows': [
        {'title': 'Payout still pending after 9 days', 'detail': 'lee@studio.example', 'trail': '11 hr', 'mark': 'ring', 'urgent': True, 'late': True}]},
    {'kind': 'list', 'label': 'Waiting', 'rows': [
        {'title': 'Refund for a duplicate order', 'detail': 'sam@example.com', 'trail': '5 hr', 'mark': 'ring'},
        {'title': 'Cannot upload a 2 GB file', 'detail': 'ana@example.com', 'trail': '1 hr', 'mark': 'ring'},
        {'title': 'Change the email of an account', 'detail': 'kim@example.com', 'trail': '40 min', 'mark': 'ring'}]},
]}

# The log of releases of the Product page (`skills/coconut/references/product-page.md`): the releases of a repository
# that does not exist, newest first.
RELEASES = 'https://github.com/acme/shop/releases'
SHIPS = [('v2.8.0', 'Nov 28', 'Buyers pay with a saved card at checkout'),
         ('v2.7.2', 'Nov 25', 'Receipts show the right tax for orders from the EU again'),
         ('v2.7.1', 'Nov 21', 'Sellers export their orders as a CSV file'),
         ('v2.7.0', 'Nov 18', 'A discount code can end on a day that the seller sets'),
         ('v2.6.3', 'Nov 12', 'Search in the library is faster for large accounts'),
         ('v2.6.2', 'Nov 7', 'Emails of a purchase arrive in the language of the buyer'),
         ('v2.6.1', 'Nov 3', 'A refund shows in the order of the buyer at once')]

PRODUCT = {'key': 'ship', 'title': 'Ship', 'accent': 'violet', 'tiles': [
    hero('Checkouts · 30 days', ORDERS, ORDERS_BEFORE, 'alt', ''),
    {'kind': 'stat', 'half': True, 'label': 'Merged', 'value': str(sum([3, 4, 2, 5, 6, 1, 2])), 'note': '7 days',
     'bars': bars([3, 4, 2, 5, 6, 1, 2]), 'unit_of': ''},
    {'kind': 'stat', 'half': True, 'label': 'In review', 'value': '6', 'note': 'Oldest: 2 days', 'bars': bars([4, 5, 7, 6, 8, 7, 6]), 'unit_of': ''},
    {'kind': 'stat', 'half': True, 'label': 'Open bugs', 'value': '4', 'tone': 'bad', 'note': '1 past SLA', 'note_tone': 'bad',
     'bars': bars([7, 6, 6, 5, 5, 4, 4]), 'unit_of': ''},
    {'kind': 'stat', 'half': True, 'label': 'Checkout rate', 'value': '3.8', 'unit': '%', 'tone': 'good',
     'delta': {'text': '+0.3', 'up': True, 'rise': True}, 'note': 'Was 3.5%', 'bars': bars([3.4, 3.5, 3.6, 3.5, 3.7, 3.9, 3.8]), 'unit_of': ''},
    {'kind': 'list', 'label': 'Needs you', 'aside': '4', 'rows': [
        {'title': 'Save the payout retry fix?', 'detail': 'Releases', 'mark': 'face', 'letter': 'R', 'to': 'coconut://chat/Releases'},
        {'title': "Turn off webhooks for the seller's endpoint?", 'detail': 'Releases', 'mark': 'face', 'letter': 'R'},
        {'title': 'Reply to the seller about the missing payout?', 'detail': 'Payouts', 'mark': 'face', 'letter': 'P'},
        {'title': 'Refund the two orders of Studio A?', 'detail': 'Coconut', 'mark': 'face', 'letter': 'C'}]},
    {'kind': 'stat', 'label': 'Shipped by week', 'aside': '8 weeks', 'value': str(sum(SHIPPED)), 'note': 'Changes since October', 'tall': True,
     'counts': True, 'even': True, 'unit_of': '', 'bars': bars(SHIPPED, WEEKS)},
    {'kind': 'list', 'label': 'Releases', 'rows': [
        *({'title': title, 'detail': name, 'trail': day, 'to': f'{RELEASES}/tag/{name}'} for name, day, title in SHIPS),
        {'title': 'All releases', 'detail': 'On GitHub', 'to': RELEASES}],
     'empty': {'title': 'No releases yet'}},
    {'kind': 'list', 'label': 'Bugs past SLA', 'aside': '1', 'tone': 'bad', 'rows': [
        {'title': 'The library page is slow on Android', 'detail': 'Priya · shop#402', 'trail': '3 days', 'mark': 'ring', 'urgent': True, 'late': True}]},
    {'kind': 'list', 'label': 'To do', 'rows': [
        {'title': 'Decide the next Discover experiment', 'detail': 'You · Nov 26', 'mark': 'ring'},
        {'title': 'Write the release notes of the week', 'detail': 'Juno · Nov 30', 'mark': 'ring'}]},
]}


def bake(name, title, content):
    text = page_index.page({'title': title, 'format': 'html', 'updated_at': UPDATED}, content, app=True)
    (PAGES / f'{name}.html').write_text(text)
    print(name, len(text))


def revenue():
    """Revenue by category: the page that is in the file, with the categories and the total of Finance."""
    held = (PAGES / 'preview-revenue.html').read_text().replace('&#39;', "'").replace('&amp;', '&')
    content = re.search(r'<main>(.*?)</main>', held, re.S).group(1)
    rows = ', '.join(f'{{name: "{name}", value: {round(value * 1000)}}}' for name, value in CATEGORIES)
    content, data = re.subn(r'const data = \{children: \[.*?\]\};', f'const data = {{children: [\n  {rows}]}};', content, flags=re.S)
    content, metric = re.subn(r'<p class="metric">.*?</p>', f'<p class="metric">${round(total(SALES), -2):,} <span class="delta">'
                              f'{change(SALES, SALES_BEFORE)[0]} vs the 30 days before</span></p>', content, flags=re.S)
    if (data, metric) != (1, 1):
        raise SystemExit('preview-revenue.html: the data or the metric of the page is not where this script looks')
    bake('preview-revenue', 'Revenue by category', content)


def board(data):
    """A board as its agent writes it: the template, then its data."""
    block = json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')
    return BOARD + '\n<script type="application/json" id="display-state">' + block + '</script>\n'


def review(data):
    """The board as a sample page of the review Mac, under its key. A row there opens no chat: the review space has
    one agent, and not the agents that the rows name. A row of the log of releases opens no address either, and the
    row "All releases" is not there: the repository of the log does not exist."""
    tiles = [{**tile, 'rows': [{key: value for key, value in row.items()
                                if key != 'to' or not value.startswith(('coconut://chat/', RELEASES))}
                               for row in tile['rows'] if row.get('to') != RELEASES]}
             if 'rows' in tile else tile for tile in data['tiles']]
    content = board({**data, 'tiles': tiles})
    # The rules of a save (`coconuts page save`): the size, and no load of a file and no use of the network.
    try:
        documents.page_to_save({'key': data['key'], 'title': data['title'], 'format': 'html', 'content': content}, agent=True)
    except Exception as refused:
        raise SystemExit(f"review/pages/{data['key']}.html: {refused}") from None
    (REVIEW / f"{data['key']}.html").write_text(content)
    print('review', data['key'], len(content))


for name, data in [('preview-grow', FINANCE), ('preview-support', SUPPORT), ('preview-ship', PRODUCT)]:
    bake(name, data['title'], board(data))
    review(data)
revenue()
print('sales', total(SALES), change(SALES, SALES_BEFORE), 'orders', total(ORDERS), change(ORDERS, ORDERS_BEFORE),
      'conversations', total(TALKS), change(TALKS, TALKS_BEFORE), 'categories', CATEGORIES, 'topics', TOPICS, 'weeks', SALES_WEEKS)
