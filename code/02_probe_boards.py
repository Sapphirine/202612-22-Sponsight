"""Probe candidate company tokens on Greenhouse and Ashby; keep the ones that respond."""
import requests, json, concurrent.futures as cf
GH = "stripe airbnb databricks dropbox cloudflare coinbase robinhood instacart reddit pinterest twilio datadog mongodb elastic okta figma asana gitlab lyft duolingo discord affirm brex plaid chime gusto toast samsara anthropic scaleai verkada rubrik illumio fivetran amplitude braze hubspot squarespace opendoor doordash pagerduty webflow carta flexport vercel mixpanel launchdarkly peloton grammarly sofi nextdoor".split()
GH += "airtable lucid gong clari sumologic newrelic zendesk sprinklr yext zuora appian alteryx box docusign smartsheet digitalocean fastly akamai rapid7 tenable varonis cyberark qualys zscaler crowdstrike sentinelone snyk wiz 1password bitwarden grammarly masterclass coursera udemy chegg quizlet khanacademy nerdwallet creditkarma upstart lendingclub marqeta bill expensify navan rippling lattice greenhouse lever workable gem hired sunrun enphase bloomenergy stem fluence eos rivian lucidmotors zoox nuro aurora wayve cruise embark kodiak pony joby archer wisk anduril shieldai saronic hadrian relativityspace astranis planet spire blacksky".split()
ASH = "ramp notion openai linear retool deel mercury vanta watershed benchling cohere runway posthog supabase replit clay ashby hex modal perplexity harvey decagon sierra glean cursor anysphere".split()
ASH += "mercor tavus elevenlabs lovable bolt suno pika luma ideogram together fireworks baseten anyscale lambda crusoe coreweave groq cerebras sambanova etched".split()
def gh(t):
    try:
        r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs", timeout=20)
        if r.ok: return ("greenhouse", t, len(r.json().get("jobs", [])))
    except Exception: pass
def ash(t):
    try:
        r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{t}", timeout=20)
        if r.ok: return ("ashby", t, len(r.json().get("jobs", [])))
    except Exception: pass
with cf.ThreadPoolExecutor(12) as ex:
    res = [x for x in list(ex.map(gh, GH)) + list(ex.map(ash, ASH)) if x]
json.dump(res, open("data/boards.json", "w"))
for x in res: print(x)
print(len(res), sum(x[2] for x in res))
