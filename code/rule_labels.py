"""Keyword-rule baseline for sponsorship language (4 classes) with quoted evidence sentence (library part)."""
import re, pandas as pd
NO = re.compile(r"(unable|not able|cannot|can't|can not|won't|will not|do not|don't|does not|doesn't|not (?:currently )?(?:able|in a position|eligible|offer|provid)\w*)[^.]{0,60}(sponsor)|"
                r"no (?:visa |work )?sponsorship|(?:work|employment|employed|authorized|authorised|legally)[^.]{0,60}without[^.]{0,25}sponsorship|without (?:the need for )?(?:current or future )?(?:visa|immigration|employer|employment)[^.]{0,20}sponsorship|not (?:be )?(?:eligible|available)[^.]{0,40}sponsorship|sponsorship (?:is )?not (?:available|offered|provided)|not (?:offer|provide)[^.]{0,30}(?:visa|sponsorship)|(?:will|does|do) not require[^.]{0,40}sponsorship", re.I)
YES = re.compile(r"(?:we|will|can|able to|may|offer|provide|support|available|eligible for)[^.]{0,40}(?:visa|h-?1b|immigration|work permit)[^.]{0,20}sponsor|(?:visa|h-?1b|immigration)[^.]{0,15}sponsorship[^.]{0,30}(?:is |are )?(?:available|offered|provided|supported)|we sponsor|will sponsor|sponsor (?:visas|work visas|h-?1b)|immigration (?:support|assistance)|visa support", re.I)
AUTH = re.compile(r"(?:authorized|authorised|eligible|legally (?:able|permitted|entitled)|right) to work (?:in|for)|work authorization|work authorisation|employment (?:eligibility|authorization)|permission to work", re.I)
def sentences(t): return re.split(r"(?<=[.!?])\s+|\s{2,}", t)
def label(text):
    sents = sentences(text)
    for name, rx in (("explicit_no", NO), ("explicit_yes", YES), ("auth_required", AUTH)):
        for s in sents:
            if rx.search(s):
                return name, s.strip()[:300]
    return "silent", ""
