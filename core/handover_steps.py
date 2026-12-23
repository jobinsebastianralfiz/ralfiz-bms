"""Turns the plain text typed in "Installation steps" into sections, numbered
steps and command boxes for the handover page. Nothing here makes HTML: the
template prints every piece, so Django still escapes it.

How it reads the text: a line in CAPITALS is a heading, "1." starts a step,
"-" is a bullet, and an indented line that looks like a command (or anything
between ``` lines) goes in a command box."""
import re

NUMBERED = re.compile(r'^(\d{1,3})[.)]\s+(.*)$')
BULLET = re.compile(r'^[-*•]\s+(.*)$')
# Lower case on purpose: a sentence such as "Python is needed" is not a command.
COMMAND = re.compile(
    r'^(\$ |\./|for \w+ in |make (?!sure )|source \S*[/.]|export \w+=|'
    r'(git|cd|npm|npx|node|yarn|pnpm|pip3?|python3?|py|uv|uvx|rm|cp|mv|mkdir|touch|chmod|chown|cat|echo|sudo|apt|'
    r'apt-get|brew|docker|docker-compose|composer|php|flutter|dart|openssl|curl|wget|ssh|scp|sqlite3|psql|mysql|'
    r'pg_dump|pg_restore|mysqldump|systemctl|nginx|certbot|gunicorn|wrangler|railway|vercel|firebase)( |$))')


# Kept as written here when a heading in capitals is turned into a sentence.
NAMES = {n.lower(): n for n in (
    'Cloudflare', 'GitHub', 'WordPress', 'Windows', 'Mac', 'Linux', 'Docker', 'Python', 'Django', 'Node.js', 'PHP',
    'Laravel', 'Flutter', 'Android', 'iPhone', 'iOS', 'Railway', 'Hostinger', 'cPanel', 'MySQL', 'PostgreSQL', 'SQL',
    'AWS', 'VPS', 'SSH', 'SSL', 'DNS', 'API', 'URL', 'APK', '.env')}


def _is_heading(line):
    return (len(line) <= 80 and line == line.upper() and sum(c.isalpha() for c in line) >= 4
            and not NUMBERED.match(line) and not BULLET.match(line))


def _sentence(title):
    """'B. PUT IT LIVE' reads better on a web page as 'B. Put it live'."""
    lead, rest = re.match(r'^([A-Z][.)] )?(.*)$', title).groups()
    words = [NAMES.get(w.lower(), w.lower()) for w in re.split(r'([\s,:?!()/]+)', rest)]
    if words[0] == words[0].lower():
        words[0] = words[0].capitalize()
    return (lead or '') + ''.join(words)


def parse_steps(text):
    """[{'title', 'blocks'}]; a block is text, bullets, code or a step with its own blocks."""
    sections = [{'title': '', 'blocks': []}]
    step, fenced, after_blank, codes = None, False, False, 0

    def add(kind, value, join):
        nonlocal codes
        blocks = step['blocks'] if step else sections[-1]['blocks']
        if join and blocks and blocks[-1]['kind'] == kind:
            blocks[-1]['lines'].append(value)
            return
        block = {'kind': kind, 'lines': [value]}
        if kind == 'code':
            codes += 1
            block['id'] = f'cmd{codes}'
        blocks.append(block)

    for raw in (text or '').expandtabs(4).splitlines():
        line = raw.strip()
        if line.startswith('```'):
            fenced, after_blank = not fenced, True
            continue
        if fenced:
            add('code', raw.rstrip(), not after_blank)
            after_blank = False
            continue
        if not line:
            after_blank = True
            continue
        indented = raw[0] == ' '
        number, bullet = NUMBERED.match(line), BULLET.match(line)
        if not indented and _is_heading(line):
            sections.append({'title': _sentence(line), 'blocks': []})
            step = None
        elif not indented and number:
            step = {'kind': 'step', 'number': number[1], 'title': number[2], 'blocks': []}
            sections[-1]['blocks'].append(step)
        else:
            if not indented and after_blank:
                step = None
            if bullet:
                add('bullets', bullet[1], True)
            elif indented and COMMAND.match(line):
                add('code', line.removeprefix('$ '), not after_blank)
            else:
                add('text', line, not after_blank)
        after_blank = False
    return [s for s in sections if s['title'] or s['blocks']]
