"""Generate a JF-format .bbl for the keys cited in a given .aux.

JF reference format: Authors (Last, First; ...; and First Last), year,
Title in sentence case, Journal volume, pages.  Books italicize the title
with (Publisher, Address); working papers say "Working paper, Institution".
natbib two-part labels are emitted so \\citet/\\citep/\\citeauthor resolve:
one author [Last(year)]; two [Last1 and Last2(year)];
three+ [Last1 et~al.(year)Last1, Last2, and Last3].
Alphabetical sort; a/b suffixes on author(-year) label collisions.
"""
import re, sys, unicodedata

BIB = 'refs_merged.bib'

PROTECT = {
    'Bayesian','Bayes','Markov','Poisson','Gaussian','Brownian','Lucas',
    'Epstein','Zin','Esscher','Girsanov','Ville','Harris','Feynman','Kac',
    'CRRA','OLG','GDP','US','U.S.','American','European','Peso','Nash',
    'Ortoleva','Anscombe','Aumann','Wald','CUSUM','Kalman','Ito','It\\^o',
    'Bernstein','Mises','Laplace','Radon','Nikodym','Doob','Meyer','I','A',
    'Merton','Ramsey','Arrow','Debreu','Pareto','England','Chapman',
    'Kolmogorov','Dirichlet','Hamilton','Jacobi','Bellman','Lipschitz',
    'Donsker','Skorokhod','Polish','Borel','Cantelli','Wiener','Levy',
    'L\\\'evy','Kullback','Leibler','Hellinger','Wasserstein','Stein',
    'Malliavin','Sharpe','CAPM','SDF','VIX','SPX','NBER','CDS','OTM',
}

def strip_braces(s):
    return s.replace('{', '').replace('}', '')

def norm(s):
    s = strip_braces(re.sub(r'\\.', '', s))
    return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()

def parse_bib(path):
    txt = open(path).read()
    entries, i = {}, 0
    for m in re.finditer(r'@(\w+)\s*\{\s*([^,\s]+)\s*,', txt):
        typ, key = m.group(1).lower(), m.group(2)
        j, depth = m.end(), 1
        while depth and j < len(txt):
            depth += {'{': 1, '}': -1}.get(txt[j], 0); j += 1
        body = txt[m.end():j-1]
        fields, fi = {}, 0
        for fm in re.finditer(r'(\w+)\s*=\s*', body):
            k = fm.group(1).lower(); p = fm.end()
            if body[p] == '{':
                d, q = 1, p + 1
                while d and q < len(body):
                    d += {'{': 1, '}': -1}.get(body[q], 0); q += 1
                fields[k] = body[p+1:q-1].strip()
            elif body[p] == '"':
                q = body.index('"', p + 1)
                fields[k] = body[p+1:q].strip()
            else:
                q = re.search(r'[,\n]', body[p:])
                fields[k] = body[p:p + (q.start() if q else len(body))].strip()
        fields['__type__'] = typ
        entries[key] = fields
    return entries

def split_authors(a):
    return [x.strip() for x in re.split(r'\s+and\s+', a.replace('\n', ' ')) if x.strip()]

def last_first(name):
    if ',' in name:
        last, first = [x.strip() for x in name.split(',', 1)]
    else:
        parts = name.split()
        last, first = parts[-1], ' '.join(parts[:-1])
    return last, first

def sentence_case(title):
    """Sentence case with brace-protection preserved and a protected list."""
    out, i, first_word, protected = [], 0, True, False
    depth = 0
    words = re.split(r'(\s+|---|--|:)', title)
    result = []
    for w in words:
        if not w or w.isspace() or w in ('---', '--', ':'):
            result.append(w); continue
        d0 = depth
        depth += w.count('{') - w.count('}')
        if d0 > 0 or '{' in w:
            result.append(w)          # brace-protected: keep verbatim
            if w.strip():
                first_word = False
            continue
        bare = re.sub(r'[^\w\.\'-]', '', w)
        if first_word or (result and result[-1] == ':'):
            result.append(w); first_word = False
        elif bare in PROTECT or re.match(r'^[A-Z][A-Z0-9\.\-]+$', bare) \
                or re.match(r"^[A-Z][a-z]*'", bare) or '-' in bare and \
                any(p in PROTECT for p in bare.split('-')):
            result.append(w)
        else:
            result.append(w[0].lower() + w[1:] if w[0].isupper() else w)
        first_word = False
    return ''.join(result)

def jf_authors(names):
    fmt = []
    for i, n in enumerate(names):
        last, first = last_first(n)
        fmt.append(f"{last}, {first}" if i == 0 else f"{first} {last}")
    if len(fmt) == 1: return fmt[0]
    if len(fmt) == 2: return f"{fmt[0]}, and {fmt[1]}"
    return ', '.join(fmt[:-1]) + f", and {fmt[-1]}"

def natbib_label(names, year):
    lasts = [last_first(n)[0] for n in names]
    lasts_n = [norm(x) for x in lasts]
    if len(lasts) == 1:
        return f"{lasts_n[0]}({year})"
    if len(lasts) == 2:
        return f"{lasts_n[0]} and {lasts_n[1]}({year})"
    full = ', '.join(lasts_n[:-1]) + f", and {lasts_n[-1]}"
    return f"{lasts_n[0]} et~al.({year}){full}"

def format_entry(key, f):
    names = split_authors(f.get('author', f.get('editor', '')))
    year = f.get('year', 'n.d.')
    title = sentence_case(f.get('title', ''))
    a = jf_authors(names)
    typ = f['__type__']
    if typ == 'book':
        pub = f.get('publisher', ''); addr = f.get('address', '')
        tail = f" ({pub}, {addr})" if addr else (f" ({pub})" if pub else "")
        body = f"{a}, {year}, \\emph{{{strip_braces(f.get('title',''))}}}{tail}."
    elif typ == 'incollection':
        bt = strip_braces(f.get('booktitle', ''))
        pub = f.get('publisher', '')
        pages = f.get('pages', '')
        tail = ' in \\emph{' + bt + '}'
        if pub: tail += ' (' + pub + ')'
        if pages: tail += ', ' + pages
        body = a + ', ' + year + ', ' + strip_braces(title) + ',' + tail + '.'
    elif typ in ('unpublished', 'techreport', 'misc') or \
            (typ == 'article' and not f.get('journal')):
        note = f.get('note', 'Working paper')
        body = f"{a}, {year}, {strip_braces(title)}, {note}."
    else:
        j = f.get('journal', ''); vol = f.get('volume', '')
        pages = f.get('pages', '').replace('--', '--')
        note = f.get('note', '')
        tail = f" \\emph{{{j}}}"
        if vol: tail += f" {vol}"
        if pages: tail += f", {pages}"
        elif note: tail += f", {note}"
        body = f"{a}, {year}, {strip_braces(title)},{tail}."
    return body

def read_cited(auxfile):
    cited = []
    for line in open(auxfile):
        m = re.match(r'\\citation\{(.+)\}', line.strip())
        if m:
            for k in m.group(1).split(','):
                k = k.strip()
                if k and k not in cited:
                    cited.append(k)
    return cited

UNION = []

def main(auxfile):
    ents = parse_bib(BIB)
    cited = read_cited(auxfile)
    missing = [k for k in cited if k not in ents]
    if missing:
        sys.stderr.write(f"MISSING KEYS: {missing}\n"); sys.exit(1)
    def sortkey(k):
        f = ents[k]
        names = split_authors(f.get('author', f.get('editor', '')))
        return (norm(last_first(names[0])[0]).lower() if names else 'zzz',
                ' '.join(norm(last_first(n)[0]).lower() for n in names),
                f.get('year', '9999'), norm(f.get('title', '')).lower())
    cited.sort(key=sortkey)
    # a/b suffixes computed on the UNION of citation sets so labels agree across documents
    ukeys = [k for k in UNION if k in ents]
    ukeys.sort(key=sortkey)
    labels = {}
    for k in ukeys:
        f = ents[k]
        names = split_authors(f.get('author', f.get('editor', '')))
        labels[k] = natbib_label(names, f.get('year', 'n.d.'))
    from collections import Counter
    base = Counter(labels.values())
    seen = Counter()
    for k in ukeys:
        lab = labels[k]
        if base[lab] > 1:
            f = ents[k]; year = f.get('year', 'n.d.')
            suf = chr(ord('a') + seen[lab]); seen[lab] += 1
            labels[k] = lab.replace(f"({year})", f"({year}{suf})")
    out = ["\\begin{thebibliography}{}", "\\interlinepenalty=0\\clubpenalty=0\\widowpenalty=0\\itemsep=0pt\\parsep=0pt\\parskip=0pt\\sloppy\\emergencystretch=3em", ""]
    for k in cited:
        out.append(f"\\bibitem[{labels[k]}]{{{k}}}")
        out.append(format_entry(k, ents[k]))
        out.append("")
    out.append("\\end{thebibliography}")
    bbl = auxfile[:-4] + '.bbl'
    open(bbl, 'w').write('\n'.join(out) + '\n')
    print(f"{bbl}: {len(cited)} entries")

if __name__ == '__main__':
    for aux in sys.argv[1:]:
        for k in read_cited(aux):
            if k not in UNION:
                UNION.append(k)
    for aux in sys.argv[1:]:
        main(aux)
