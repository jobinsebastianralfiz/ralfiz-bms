"""Build the Learn Claude Code course (track `claude`) from ralfiz-claude-code-course.html.

The course page keeps its content as JSON in <script id="course-data">: a list of
sections (id, num, title, group, time, project, md) and quizzes keyed by section
id ({q, o, a, e}). This script converts it to the Academy package format:

- each section becomes a lesson; its group becomes the domain
- the markdown is rendered and mapped onto the tags academy/sanitize.py keeps
  (h2/h4 -> h3, links -> "text (url)", callouts -> callout / example boxes)
- "> [!TERMS]" callouts become the lesson's key terms
- the first numbered list under a "Lab" or "Exercise" heading becomes the lab steps
- a lesson with no lab steps and no quiz gets one reading step, so it is not
  counted as done before the learner opens it
- the two interactive widgets become static content: the architecture diagram a
  table of its parts, the prompt builder a worked four-part prompt

    python academy/content/sources/build_claude_course.py
    python manage.py import_labs
"""
import json
import re
from html import escape
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
SRC = HERE / 'ralfiz-claude-code-course.html'
OUT = HERE.parent / 'claude.json'
TRACK = 'claude'

CALLOUT_CLASS = {'ANALOGY': 'example', 'WARN': 'warn', 'WARNING': 'warn', 'CAUTION': 'warn'}

ARCH_HTML = """<h3>SlotWise architecture: the parts</h3>
<table><thead><tr><th>Part</th><th>Runs on</th><th>What it does</th></tr></thead><tbody>
<tr><td>Customer</td><td>Browser</td><td>Books on the business's own subdomain</td></tr>
<tr><td>Owner and staff</td><td>Browser</td><td>Dashboard and calendar</td></tr>
<tr><td>Next.js web app</td><td>Vercel</td><td>Booking page per tenant subdomain, rendered on the server; admin dashboard with a typed API client from openapi.yaml. Talks to the API over REST with a JWT.</td></tr>
<tr><td>FastAPI API</td><td>Railway (2 replicas)</td><td>Thin routers, services and a TenantScopedRepository. Auth, slot engine, 10-minute booking holds, payments. Every booking passes through it.</td></tr>
<tr><td>PostgreSQL 16</td><td>Railway</td><td>tenant_id + row-level security; an exclusion constraint rejects overlapping bookings</td></tr>
<tr><td>Redis</td><td>Railway</td><td>Job queue for the worker, OTP and login rate limits, slot cache per tenant</td></tr>
<tr><td>ARQ worker</td><td>Railway</td><td>Reminders 24 h and 2 h before, releases unpaid holds after 10 minutes</td></tr>
<tr><td>Razorpay</td><td>External</td><td>Signed payment webhooks to the API; the source of truth for payment</td></tr>
<tr><td>WhatsApp and email</td><td>External</td><td>Cloud API templates and Resend, sent by the worker</td></tr>
</tbody></table>"""

PROMPT_HTML = """<div class="example"><p><strong>The four-part prompt, filled in</strong></p>
<p><strong>What:</strong> Add a search box that filters the notes list by title as I type.<br>
<strong>Where:</strong> app/page.tsx and components/NotesList.tsx only.<br>
<strong>Constraints:</strong> No new packages. Keep the existing styles. Search is case-insensitive.<br>
<strong>Verify:</strong> Run npm test and npm run build; both must pass. Tell me how to check it in the browser.</p></div>"""


def minutes(text):
    nums = [int(n) for n in re.findall(r'\d+', text or '')]
    if not nums:
        return 0
    n = nums[0]
    return n * 60 if 'hour' in text else n


def inline_links(md):
    """[text](url) -> text (url): the lesson HTML keeps no <a> tags."""
    def sub(m):
        text, url = m.group(1), m.group(2)
        return text if text.strip('`') == url or url.startswith('#') else f'{text} ({url})'
    return re.sub(r'(?<!!)\[([^\]]+)\]\(([^)\s]+)\)', sub, md)


def split_callouts(md):
    """Pull out "> [!KIND] Title" blockquotes. Returns (md with placeholders, blocks, terms)."""
    lines, out, blocks, terms = md.split('\n'), [], [], []
    i = 0
    while i < len(lines):
        m = re.match(r'>\s*\[!([A-Z]+)\]\s*(.*)', lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        kind, title, body = m.group(1), m.group(2).strip(), []
        i += 1
        while i < len(lines) and lines[i].startswith('>'):
            body.append(lines[i][1:].lstrip() if lines[i] != '>' else '')
            i += 1
        text = '\n'.join(body)
        if kind == 'TERMS':
            for t, d in re.findall(r'\*\*([^*]+?):\*\*\s*(.+?)(?=\s*\*\*[^*]+?:\*\*|$)', text, re.S):
                terms.append({'term': t.strip(), 'definition': ' '.join(d.split())})
            if terms:
                continue
        inner = render(text)
        head = f'<p><strong>{escape(title)}</strong></p>' if title else ''
        blocks.append(f'<div class="{CALLOUT_CLASS.get(kind, "callout")}">{head}{inner}</div>')
        out.append(f'\n@@BLOCK{len(blocks) - 1}@@\n')
    return '\n'.join(out), blocks, terms


def render(md):
    md = re.sub(r'^(\s*[-*]) \[[ xX]\] ', r'\1 ', md, flags=re.M)  # task lists -> plain lists
    html = markdown.markdown(inline_links(md), extensions=['tables', 'fenced_code', 'sane_lists'])
    html = re.sub(r'<(/?)h[1245]\b[^>]*>', r'<\1h3>', html)
    html = re.sub(r'<pre><code[^>]*>', '<pre class="code"><code>', html)
    html = re.sub(r'<(/?)b>', r'<\1strong>', html)
    html = re.sub(r'<(/?)i>', r'<\1em>', html)
    html = re.sub(r'<hr\s*/?>', '', html)
    html = re.sub(r'<blockquote>\s*', '<div class="callout">', html).replace('</blockquote>', '</div>')
    return html


def strip_tags(html):
    return ' '.join(re.sub(r'<[^>]+>', '', html).replace('&amp;', '&').replace('&lt;', '<')
                    .replace('&gt;', '>').replace('&quot;', '"').split())


def lab_steps(html):
    """The first <ol> after a Lab/Exercise heading: steps out, list removed from the body."""
    for h in re.finditer(r'<h3>([^<]*\b(?:Lab|Exercise)\b[^<]*)</h3>', html):
        rest = html[h.end():]
        nxt = rest.find('<h3>')
        ol = re.search(r'<ol>(.*?)</ol>', rest[:nxt] if nxt != -1 else rest, re.S)
        if not ol:
            continue
        steps = [strip_tags(li) for li in re.findall(r'<li>(.*?)</li>', ol.group(1), re.S)]
        start = h.end() + ol.start()
        note = '<p>Work through the steps in the <strong>Lab</strong> panel and tick each one off.</p>'
        return html[:start] + note + html[h.end() + ol.end():], steps
    return html, []


def lesson(sec, quiz):
    md = sec['md']
    md = md.replace('<div data-widget="arch"></div>', '@@ARCH@@').replace(
        '<div data-widget="prompt-builder"></div>', '@@PROMPT@@')
    md, blocks, terms = split_callouts(md)
    html = render(md)
    for n, b in enumerate(blocks):
        html = re.sub(rf'<p>@@BLOCK{n}@@</p>|@@BLOCK{n}@@', lambda _m, b=b: b, html)
    html = re.sub(r'<p>@@ARCH@@</p>|@@ARCH@@', lambda _m: ARCH_HTML, html)
    html = re.sub(r'<p>@@PROMPT@@</p>|@@PROMPT@@', lambda _m: PROMPT_HTML, html)
    html, steps = lab_steps(html)
    quiz = quiz or []
    if not steps and not quiz:
        # Academy counts a lesson with no lab and no quiz as done before it is opened.
        steps = ['Read this lesson to the end and note any questions for your mentor.']
    first = re.search(r'<p>(.*?)</p>', html, re.S)
    summary = f'<p>{first.group(1)}</p>' if first else ''
    if sec.get('project'):
        summary += f'<p><strong>You build:</strong> {escape(sec["project"])}</p>'
    return {
        'id': f'cc-{sec["id"]}', 'num': sec['num'] if sec['num'] not in ('i', '★') else '',
        'title': sec['title'], 'minutes': minutes(sec.get('time')),
        'summaryHtml': summary, 'contentHtml': html, 'terms': terms, 'examTip': '',
        'lab': {'files': [], 'steps': steps, 'check': []},
        'quiz': [{'question': q['q'], 'options': q['o'], 'answer': q['a'],
                  'explanation': q.get('e', '')} for q in quiz],
        'widget': None, 'sorter': None,
    }


def main():
    s = SRC.read_text(encoding='utf-8')
    tag = '<script id="course-data" type="application/json">'
    a = s.index(tag) + len(tag)
    data = json.loads(s[a:s.index('</script>', a)])
    domains, by_group = [], {}
    for sec in data['sections']:
        g = sec['group']
        if g not in by_group:
            name = g.split(' · ', 1)[-1] if ' · ' in g else g
            weight = g.split(' · ', 1)[0] if ' · ' in g else g
            by_group[g] = {'id': f'ccd{len(domains)}', 'name': name, 'weight': weight, 'blurb': '', 'lessons': []}
            domains.append(by_group[g])
        by_group[g]['lessons'].append(lesson(sec, data['quizzes'].get(sec['id'], [])))
    blurbs = {'Start here': 'How the course works and how to get the most from it.',
              'Claude basics': 'What Claude is, how to prompt it well, and how to use AI safely.',
              'Mini projects': 'Three small builds with Claude Code: a portfolio page, a Python expense tracker, a Next.js notes app.',
              'Medium project': 'ClinicBook, a clinic booking app: plan, architecture, features with tests, Skills, subagents, hooks and MCP.',
              'Larger project': 'SlotWise, a multi-business SaaS: security, payments, team workflow, deployment and automation.',
              'Finish': 'Your own product, built and deployed end to end, plus a reference.'}
    for d in domains:
        d['blurb'] = blurbs.get(d['name'], '')
    lessons = sum(len(d['lessons']) for d in domains)
    track = {
        'id': TRACK, 'code': 'Claude Code', 'name': 'Learn Claude Code',
        'level': 'Beginner to advanced', 'status': 'Live', 'outline': 'Dec 2026',
        'order': 'Start here, then Levels 0 to 3 in order, then the capstone',
        'blurb': ('Learn Claude Code step by step, from your first prompt to a live SaaS. '
                  'Claude basics, three mini projects, a clinic booking app and a multi-business '
                  'SaaS with payments, tests, CI and deployment.'),
        'facts': [[str(lessons), 'lessons from first prompt to production'],
                  ['5', 'projects you build along the way'],
                  [str(data.get('quizCount') or sum(len(l['quiz']) for d in domains for l in d['lessons'])), 'quiz questions'],
                  ['1', 'capstone: your own product, deployed']],
        'tool': 'Claude Code, Git and VS Code', 'guide': 'https://code.claude.com/docs',
        'note': f'Checked against Claude Code on {data.get("verified", "")}. Claude Code changes often: '
                'if a command looks different, check the official docs.',
        'data': [], 'category': 'development', 'domains': domains, 'questionBank': [],
    }
    OUT.write_text(json.dumps(track, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{OUT.name}: {len(domains)} domains, {lessons} lessons, '
          f'{sum(len(l["quiz"]) for d in domains for l in d["lessons"])} quiz questions, '
          f'{sum(len(l["lab"]["steps"]) for d in domains for l in d["lessons"])} lab steps, '
          f'{sum(len(l["terms"]) for d in domains for l in d["lessons"])} terms')


if __name__ == '__main__':
    main()
