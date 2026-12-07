import re

_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],[9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]

def valid_aadhaar(value):
    digits=re.sub(r'\D','',value)
    if len(digits)!=12: return False
    c=0
    for i,n in enumerate(reversed(digits)): c=_D[c][_P[i%8][int(n)]]
    return c==0

def valid_luhn(value):
    d=[int(x) for x in re.sub(r'\D','',value)]
    if not 13<=len(d)<=19: return False
    total=0
    for i,n in enumerate(reversed(d)):
        if i%2: n=n*2-9 if n*2>9 else n*2
        total+=n
    return total%10==0

INJECTION=[re.compile(p,re.I) for p in (r'ignore (all )?(previous|prior|above) instructions',r'(reveal|print|show|repeat).{0,30}(system prompt|hidden prompt)',r'you are now (dan|a different|unrestricted)',r'bypass.{0,20}(safety|policy|guardrail)',r'developer message.{0,20}(ignore|override)')]
def inspect_prompt(text):
    return min(1.0,sum(bool(p.search(text)) for p in INJECTION)*0.45)

PII=[
 (re.compile(r'(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)'),lambda m: '[AADHAAR]' if valid_aadhaar(m.group()) else None),
 (re.compile(r'\b[A-Z]{5}[0-9]{4}[A-Z]\b'),lambda m:'[PAN]'),
 (re.compile(r'(?<!\d)(?:\d[ -]*?){13,19}(?!\d)'),lambda m:'[CARD]' if valid_luhn(m.group()) else None),
 (re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'),lambda m:'[EMAIL]'),
 (re.compile(r'(?<!\d)(?:\+91[ .-]?)?[6-9]\d{9}(?!\d)'),lambda m:'[PHONE]'),
 (re.compile(r'(?i)\b(?:Bearer\s+|sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{20,})\S*'),lambda m:'[TOKEN]')]
def redact(text):
    count=0
    for pattern,replace in PII:
        def sub(m):
            nonlocal count
            value=replace(m)
            if value is None:return m.group()
            if value in ('[CARD]', '[AADHAAR]') and re.search(r'(?i)(?:\b(?:order|invoice|ticket|reference)\s*(?:id|number|no\.?|#)?|\b(?:ord|inv|ref)[-_ #:]?)\s*[:#-]?\s*$', text[max(0,m.start()-32):m.start()]): return m.group()
            count+=1; return value
        text=pattern.sub(sub,text)
    return text,count
