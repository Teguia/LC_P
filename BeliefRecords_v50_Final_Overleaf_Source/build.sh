#!/bin/bash
# One-source build: three wrappers over content/{main_body,appendix}.tex
set -e
cd "$(dirname "$0")/wrappers"
build_core() {
# v42: byte-reproducible PDFs. SOURCE_DATE_EPOCH + FORCE_SOURCE_DATE make
# pdfTeX write deterministic /CreationDate, /ModDate and /ID, so an independent
# cold reconstruction of the same source yields bit-identical artifacts. The
# epoch is pinned to the release tag rather than "now"; Matplotlib figures
# suppress their own embedded CreationDate at savefig.
export SOURCE_DATE_EPOCH=1735689600
export FORCE_SOURCE_DATE=1

for w in jf_submission working_paper; do pdflatex -interaction=nonstopmode -draftmode $w.tex >/dev/null 2>&1 || true; done
python3 - <<'PY'
import re
app=set(re.findall(r'\\label\{([^}]+)\}', open('../content/appendix.tex').read()))
out=[l for l in open('jf_submission.aux') if (m:=re.match(r'\\newlabel\{([^}]+)\}',l)) and m.group(1) not in app]
open('jf_submission_xr.aux','w').writelines(out)
PY
pdflatex -interaction=nonstopmode -draftmode internet_appendix.tex >/dev/null 2>&1 || true
python3 - <<'PY'
# labels-only view of the IA aux for the JF wrapper's xr (drop \bibcite to
# avoid natbib multiply-defined collisions with the JF's own bibliography)
out=[l for l in open('internet_appendix.aux') if l.startswith('\\newlabel')]
open('internet_appendix_xr.aux','w').writelines(out)
PY
python3 make_bbl.py jf_submission.aux working_paper.aux internet_appendix.aux
# Combined-object dedup (Refine word budget): entries cited in BOTH the main
# article and the IA appear only in the main list; the IA keeps its
# appendix-only entries plus a pointer note. Standalone IA remains readable
# (author-year cites resolve to the main article's list, as the note states).
python3 - <<'PYDEDUP'
import re
def cited(aux):
    ks=set()
    for l in open(aux):
        m=re.match(r'\\citation\{(.+)\}', l)
        if m:
            for k in m.group(1).split(','): ks.add(k.strip())
    return ks
main=cited('jf_submission.aux'); ia=cited('internet_appendix.aux')
overlap=main & ia
b=open('internet_appendix.bbl').read()
items=re.split(r'(?=\\bibitem)', b)
head=items[0]; kept=[]; dropped=0
for it in items[1:]:
    m=re.search(r'\\bibitem\[[^\]]*\]\{([^}]*)\}', it) or re.search(r'\\bibitem\{([^}]*)\}', it)
    if m and m.group(1) in overlap: dropped+=1
    else: kept.append(it)
open('internet_appendix.bbl','w').write(head+''.join(kept))
chk=open('internet_appendix.bbl').read()
import sys
bad=[k for k in overlap if re.search(r'\\bibitem(\[[^\]]*\])?\{'+re.escape(k)+r'\}', chk)]
if bad: print("IA bbl dedup FAIL: overlap entries survive:", bad); sys.exit(1)
print(f"IA bbl dedup: dropped {dropped} main-overlap entries, kept {len(kept)}; zero overlap survivors")
PYDEDUP
for pass in 1 2; do
  for w in jf_submission working_paper internet_appendix; do pdflatex -interaction=nonstopmode $w.tex >/dev/null 2>&1 || true; done
  python3 - <<'PY'
import re
app=set(re.findall(r'\\label\{([^}]+)\}', open('../content/appendix.tex').read()))
out=[l for l in open('jf_submission.aux') if (m:=re.match(r'\\newlabel\{([^}]+)\}',l)) and m.group(1) not in app]
open('jf_submission_xr.aux','w').writelines(out)
PY
done
pdflatex -interaction=nonstopmode internet_appendix.tex >/dev/null 2>&1 || true
}
AUXH_PREV=""
XSTABLE=0
for CYC in 1 2 3; do
  build_core
  AUXH=$(cat *.aux *_xr.aux 2>/dev/null | sha256sum | cut -d" " -f1)
  if [ "$AUXH" = "$AUXH_PREV" ]; then echo "XREF FIXED-POINT PASS (aux stable at cycle $CYC)"; XSTABLE=1; break; fi
  AUXH_PREV="$AUXH"
done
STATUS=0
if [ "$XSTABLE" -ne 1 ]; then echo "XREF FIXED-POINT FAIL: aux never stabilized in 3 cycles"; STATUS=1; fi
for w in jf_submission working_paper internet_appendix; do
  F=$(grep -c '^! ' $w.log || true); U=$(grep -c 'Reference.*undefined' $w.log || true); M=$(grep -c 'multiply' $w.log || true)
  echo "$w: fatal=$F undef=$U mult=$M pages=$(pdfinfo $w.pdf 2>/dev/null | awk '/Pages/{print $2}')"
  if [ "$F" -gt 0 ] || [ "$U" -gt 0 ] || [ "$M" -gt 0 ]; then STATUS=1; fi
done
# The combined JF submission object is part of the certified build.
pdfunite jf_submission.pdf internet_appendix.pdf jf_submission_with_IA.pdf
echo "jf_submission_with_IA: pages=$(pdfinfo jf_submission_with_IA.pdf | awk '/Pages/{print $2}') sha256=$(sha256sum jf_submission_with_IA.pdf | cut -d' ' -f1)"
# --- production gates ---
for W in jf_submission working_paper internet_appendix; do
  python3 ../../scripts/preflight.py $W.pdf 1.5 1.5 1.0 || STATUS=1
done
python3 ../../scripts/xref_check.py || STATUS=1
JP=$(pdfinfo jf_submission.pdf | awk '/Pages/{print $2}')
# Fatal JF page gate: 61 physical = 60 counted (disclosure page excluded), the
# Journal of Finance formal maximum. The F1 deferred-debt allowance was retired
# once the debt was repaid; do not reinstate it without an explicit author decision.
if [ "$JP" -gt 61 ]; then echo "PAGECOUNT FAIL: jf=$JP exceeds the JF limit (60 counted)"; STATUS=1; else echo "PAGECOUNT PASS: jf=$JP (counted $((JP-1)))"; fi

# v25 gates (v24 review, item 4): duplicate hyperlink destinations and large boxes
DUP=0; BIGBOX=0
for w in jf_submission working_paper internet_appendix; do
  D=$(grep -c "destination with the same identifier" $w.log 2>/dev/null || true)
  B=$(grep -o "Overfull .hbox ([0-9.]*pt" $w.log 2>/dev/null | awk -F"(" '$2+0>20' | wc -l)
  DUP=$((DUP+D)); BIGBOX=$((BIGBOX+B))
done
if [ "$DUP" -gt 0 ]; then echo "DESTGATE FAIL: $DUP duplicate hyperref destination warnings"; STATUS=1; else echo "DESTGATE PASS: zero duplicate hyperref destinations in all wrapper logs"; fi
if [ "$BIGBOX" -gt 0 ]; then echo "BOXGATE FAIL: $BIGBOX overfull boxes above 20pt"; STATUS=1; else echo "BOXGATE PASS: zero overfull boxes above 20pt"; fi
[ "$STATUS" -eq 0 ] && echo "GATES PASS" || echo "GATES FAIL"
exit $STATUS
