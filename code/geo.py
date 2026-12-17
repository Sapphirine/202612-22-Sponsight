"""Classify a job post's location string as US / non-US / unclear (heuristic)."""
import re
ST = "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
FULL = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|"
        "massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|"
        "pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming|district of columbia")
NON = (r"china|shanghai|beijing|shenzhen|hong kong|taiwan|taipei|london|united kingdom|\buk\b|england|ireland|dublin|germany|berlin|munich|frankfurt|france|paris|spain|madrid|barcelona|netherlands|"
       r"amsterdam|poland|warsaw|sweden|stockholm|switzerland|zurich|italy|milan|portugal|lisbon|denmark|norway|finland|india|bangalore|bengaluru|hyderabad|mumbai|delhi|pune|gurugram|chennai|"
       r"singapore|japan|tokyo|korea|seoul|australia|sydney|melbourne|new zealand|canada|toronto|vancouver|montreal|ontario|mexico|brazil|sao paulo|são paulo|argentina|colombia|chile|costa rica|israel|"
       r"tel aviv|dubai|uae|qatar|doha|kuwait|saudi|abdullah|turkey|istanbul|south africa|nigeria|kenya|egypt|philippines|manila|vietnam|thailand|bangkok|indonesia|jakarta|malaysia|emea|apac|"
       r"latam|europe|belgium|antwerp|austria|czech|romania|bulgaria|hungary|greece|ukraine|lithuania|estonia|latvia|serbia|belgrade|global|tbilisi|noida|ottawa|luxembourg|bucharest|reykjav|zagreb|brussels|phnom penh|cambodia|iceland|croatia|,\\s*ch\\b|,\\s*ind\\b|,\\s*hrv\\b")
US_WORDS = r"united states|\busa\b|\bu\.s\.|\bus\b|\bnyc\b|new york|san francisco|san mateo|seattle|austin|boston|chicago|los angeles|denver|atlanta|miami|dallas|houston|mountain view|palo alto|sunnyvale|san jose|menlo park|bellevue|portland|brooklyn|\bamer\b"
def geo(loc):
    l = str(loc or "")
    if re.search(NON, l, re.I) and not re.search(r"united states|\busa\b|\bus\b|\bamer\b", l, re.I): return "non-US"
    if (re.search(US_WORDS, l, re.I) or re.search(r",\s*(" + "|".join(ST) + r")\b", l) or re.search(r"\b(" + "|".join(ST) + r")\b\s*$", l)
            or re.search(r"\b(" + FULL.replace(" ", r"\s") + r")\b", l, re.I)): return "US"
    return "unclear"
