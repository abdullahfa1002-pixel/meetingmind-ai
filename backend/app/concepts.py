"""Low-memory phrase ranking shared by keyword extraction and report headings."""
import math
import re
from collections import Counter, defaultdict

from .roman import romanize

ROMAN_STOP = frozenset("""
aa aap ap apka apki aaj ab abhi acha achha acha aik ek iss is es us uss ins un aur or awr b bas
bata bataye batao bohat bahut buhat bhi bhee bht dekhein dekho dena di dia diya do dya ga ge gi gaya gya
hai hay hey hain hen he haiin haan han hnn ho hoga hogi hota hoti hotay hote hon hun hoon hua hue hui
hum ham humne hamne humara hamara hamari humari hamare humare in inn itna itni ja jai jae jaye jayega
jata jati jatay jate jaise jesay jaisay jis jin jo jab jb ka kaa kab kahaan kahan kaha kahi kahin kahay
kar kr kare karein karen karenge karna krna karni karnay karne karta karti kartay karte karke karkay
karo kia kya kay ke ki kii k ky kis kisi kitna kitni ko koo konsi konsa kuch kch kyun kyon kyu kyunke
laay le lee li lia liya lya lein lena lenay lekar lekr liye lie lye laga lagta lagti
mai main mein me maiin may mera meri meray mere mil mera mujhe mjhe muje mje na naa nah nahin nahi nai
nehin ne nay nahiin par parr per pe pay phir phr rha rhi rhe raha rahi rahe rahay sa saa sab sakta sakti
sakte saktay se say sey sir sirf srf sath saath tak tau tab tha thaa thay the thi thee thora thori
thore thoray thoda thodi thik theek thk to toh tou tu tume tum tumhen tumhein tumhara tumhari tumhare
udhar yahan yahaan yaha yeh ye yhay ya yani yaani yanee wala wali walay wale wahan waha woh vo wo
wala akhir akher fir agar agr magar lekin lakin chalo ji jee jahaan jahan dekha dekhi jese
apna apne apni apnon aray arey achi achay asay aisa aise aisi aysi aisy baat baaten basay
chah chahat chahte chahtey chaahte chahiye chahiay chal chalain chaley chor dekh
dekha dekhen dekhein dhyan galat ghalat sahi idhar isay isko kah kahna keh kehna kaho
kehlo kehke kehkar maam mam madam marzi mrzi marzee milay naheen ooper pta pata
pas paas phle pahle pehle poora pura poori puri reh rehna rah samajh samjha samjhe samjhein sikha
tha thaa thaki thhe thhi upar usay utha waise wesay waisay waisa yani yehin zahir
""".split())
EN_STOP = frozenset("""
a about above across after again against all also am an and any are as at be because been before being below
between both but by can cannot could did do does doing done down during each either else end enough etc even
every few first for from further get gets getting give given go goes going got had has have having
he her here hers herself him himself his how i if in inside into is it its itself just keep last let
like lot made make many may me might more most much must my myself near need neither never next no nor
not now of off often okay ok on once one only onto or other ought our ours ourselves out over own
part people please really rather right said same say says see several shall she should since so some
something someone sometimes still such sure take than that the their theirs them themselves then there
these they this those though through thus till to too towards under until up upon us use used using very
want was way we well were what whatever when where whenever whether which while who whom whose why will with
within without work would yes yet you your yours yourself yourselves huh hmm um uh yeah alright means meaning
example examples question questions class today lecture session chapter thing things called
""".split())
STOP = ROMAN_STOP | EN_STOP
ALIASES = {
    "kyaa": "kya", "meinn": "mein", "aurr": "aur", "bhee": "bhi",
    "nahii": "nahi", "nhi": "nahi", "yeaa": "ye", "yhi": "ye", "usko": "us",
    "IDs": "id", "ids": "id",
}
TOKEN = re.compile(r"[^\W\d_][\w]*(?:[+#./-][\w]+|[+#]{1,2})*", re.UNICODE)
PHRASE_BREAK = re.compile(r"[,;:!?؟۔]|\.(?=\s|$)")


def canonical(token):
    value = token.casefold()
    value = ALIASES.get(value, value)
    compressed = re.sub(r"(.)\1{2,}", r"\1", value)
    return compressed if compressed in STOP else value


def words(text):
    return [canonical(token) for token in TOKEN.findall(romanize(text))
            if len(token) >= 2 and canonical(token) not in STOP]


def candidates(text):
    for part in PHRASE_BREAK.split(romanize(text)):
        run = []
        for raw in TOKEN.findall(part) + [""]:
            key = canonical(raw)
            if (len(raw) >= 3 or raw.isupper() and len(raw) >= 2) and key not in STOP:
                run.append((key, raw if raw.isupper() and len(raw) >= 2 else raw.casefold()))
                continue
            for i in range(len(run)):
                for size in range(1, min(3, len(run) - i) + 1):
                    selected = run[i:i + size]
                    yield tuple(word for word, _ in selected), " ".join(name for _, name in selected)
            run.clear()


def rank(evidence, limit=16, excluded=()):
    totals = Counter()
    frequency = Counter()
    best = {}
    spellings = defaultdict(Counter)
    excluded = {canonical(item) for item in excluded}
    for source in evidence:
        items = {}
        for phrase, display in candidates(source["text"]):
            if len(phrase) == 1 and phrase[0] in excluded:
                continue
            totals[phrase] += 1
            spellings[phrase][display] += 1
            items[phrase] = display
        frequency.update(items.keys())
        for phrase in items:
            previous = best.get(phrase)
            if previous is None or previous.get("uncertain") and not source.get("uncertain"):
                best[phrase] = source
    length = max(1, len(evidence))

    def score(key):
        tf = frequency[key]
        idf = math.log1p(length / tf)
        phrase_weight = {1: 1.0, 2: 1.55, 3: 1.65}[len(key)]
        if len(key) > 1:
            association = tf / min(frequency.get((word,), tf) for word in key)
            phrase_weight *= 0.72 + 0.45 * association
        phrase_weight *= 1 + 0.18 * sum(word.endswith(
            ("tion", "sion", "ity", "ment", "ive", "ware", "ical", "able", "ency", "age", "ysis")
        ) for word in key)
        return math.log1p(tf) * idf * phrase_weight

    # Recurring expressions outrank accidental adjacency in long transcripts.
    pool = [key for key in frequency if len(key) == 1 or frequency[key] > 1 or length <= 12]
    ranked = sorted(pool, key=lambda key: (-score(key), -len(key), key))
    selected = []
    for key in ranked:
        if any((set(key) <= set(old) or set(old) <= set(key)) for old in selected):
            continue
        selected.append(key)
        if len(selected) == limit:
            break
    return [{"term": spellings[key].most_common(1)[0][0], "count": totals[key], "evidence": best[key]}
            for key in selected]
