"""Natural-language Voice Search parser & localized response builder for Pilgrim Portal."""

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db.models import Location
from app.services.spatial import haversine_km

# Supplementary multilingual aliases keyed by Location.code (never hardcodes buses/routes/ETAs).
LOCATION_ALIASES: dict[str, list[str]] = {
    "EMG-PUSHKAR": ["pushkar emergency", "emergency gate", "అత్యవసర ద్వారం", "आपातकालीन द्वार"],
    "GHAT-PUSHKAR": [
        "pushkar ghat",
        "pushkara ghat",
        "pushkar",
        "పుష్కర్ ఘాట్",
        "పుష్కర ఘాట్",
        "పుష్కర్",
        "పుష్కర",
        "पुष्कर घाट",
        "पुष्कर",
    ],
    "GHAT-KOTILINGALA": [
        "kotilingala ghat",
        "kotilingala",
        "కోటిలింగాల ఘాట్",
        "కోటిలింగాల",
        "कोटिलिंगाला घाट",
        "कोटिलिंगाला",
    ],
    "GHAT-MARKANDEYA": [
        "markandeya ghat",
        "markandeya",
        "మార్కండేయ ఘాట్",
        "మార్కండేయ",
        "मार्कंडेय घाट",
        "मार्कंडेय",
    ],
    "GHAT-SARASWATI": [
        "saraswati ghat",
        "saraswati",
        "సరస్వతి ఘాట్",
        "సరస్వతి",
        "सरस्वती घाट",
        "सरस्वती",
    ],
    "GHAT-GOWTHAMI": [
        "gowthami ghat",
        "gautami ghat",
        "gowthami",
        "గౌతమి ఘాట్",
        "గౌతమి",
        "गौतमी घाट",
        "गौतमी",
    ],
    "GHAT-KOVVUR": [
        "kovvur ghat",
        "goshpada ghat",
        "kovvur goshpada",
        "కొవ్వూరు గోష్పాద ఘాట్",
        "గోష్పాద ఘాట్",
        "కొవ్వూరు ఘాట్",
        "कोव्वूर घाट",
        "गोष्पाद घाट",
    ],
    "RAIL-RJY": [
        "rajahmundry railway station",
        "rajahmundry station",
        "rajahmundry",
        "rajamahendravaram",
        "rjy",
        "రాజమండ్రి రైల్వే స్టేషన్",
        "రాజమండ్రి",
        "రాజమహేంద్రవరం",
        "राजमंड्री रेलवे स्टेशन",
        "राजमंड्री",
        "राजमहेंद्रवरम",
    ],
    "RAIL-GVN": [
        "godavari railway station",
        "godavari station",
        "gvn",
        "గోదావరి రైల్వే స్టేషన్",
        "గోదావరి స్టేషన్",
        "गोदावरी रेलवे स्टेशन",
        "गोदावरी स्टेशन",
    ],
    "RAIL-SLO": ["samalkot", "slo", "సామర్లకోట", "सामरलकोटा"],
    "RAIL-NDD": ["nidadavole", "ndd", "నిడదవోలు", "निडदवोलु"],
    "RAIL-EE": ["eluru railway", "ఏలూరు రైల్వే", "एलुरु रेलवे"],
    "BUS-GOKAVARAM": [
        "gokavaram bus stand",
        "gokavaram",
        "గోకవరం బస్ స్టాండ్",
        "గోకవరం",
        "गोकवरम बस स्टैंड",
        "गोकवरम",
    ],
    "TERM-LAL": ["lalacheruvu", "లాలాచెరువు", "लालाचेरुवु"],
    "TERM-DIW": ["diwancheruvu", "దివాన్‌చెరువు", "దివాంచెరువు", "दिवानचेरुवु"],
    "TERM-KON": ["konthamuru", "కొంతమూరు", "कोंथमुरु"],
    "TERM-KAT": ["kateru", "కాతేరు", "कातेरु"],
    "TERM-KOV": ["kovvur bus", "kovvur complex", "kovvur", "కొవ్వూరు", "कोव्वूर"],
    "TERM-VEM": ["vemagiri", "వేమగిరి", "वेमगिरी"],
    "TERM-MOR": ["morampudi", "మోరంపూడి", "मोरमपुडी"],
    "TERM-BOM": ["bommuru", "బొమ్మూరు", "बोम्मुरु"],
    "TERM-DOW": ["dowleswaram", "ధవళేశ్వరం", "धवलेश्वरम"],
    "TERM-RAJ": ["rajanagaram", "రాజనగరం", "राजनगरम"],
    "HUB-AMALAPURAM": ["amalapuram", "అమలాపురం", "अमलापुरम"],
    "HUB-ANTARVEDI": ["antarvedi", "అంతర్వేది", "अंतरवेदी"],
    "HUB-POLAVARAM": ["polavaram", "పోలవరం", "पोलावरम"],
    "HUB-ELURU": ["eluru", "ఏలూరు", "एलुरु"],
    "TMP-KOTILINGESWARA": [
        "kotilingeswara temple",
        "kotilingeswara",
        "కోటిలింగేశ్వర",
        "कोटिलिंगेश्वर",
    ],
    "TMP-DRAKSHARAMAM": ["draksharamam", "ద్రాక్షారామం", "द्राक्षारामम"],
    "ACC-PUSHKARNAGAR": ["pushkar nagar", "tent city", "పుష్కర్ నగర్", "టెంట్ సిటీ", "पुष्कर नगर"],
}

CURRENT_LOC_PATTERNS = [
    "current location",
    "my location",
    "use my gps",
    "my gps",
    "near me",
    "around me",
    "from here",
    "where i am",
    "నా దగ్గరలో",
    "నా దగ్గర",
    "ప్రస్తుత స్థానం",
    "నా ప్రస్తుత",
    "నా లొకేషన్",
    "ఇక్కడ నుండి",
    "ఇక్కడి నుండి",
    "వర్తమాన స్థానం",
    "naa daggara",
    "na daggara",
    "daggarlo",
    "మెరా వర్తమాన్",
    "मेरा वर्तमान स्थान",
    "वर्तमान स्थान",
    "मेरी लोकेशन",
    "मेरे पास",
    "यहाँ से",
    "यहां से",
    "mere paas",
    "meri location",
]

NEAREST_GHAT_PATTERNS = [
    "nearest ghat",
    "closest ghat",
    "nearby ghat",
    "near ghat",
    "దగ్గరలోని ఘాట్",
    "దగ్గరలో ఉన్న ఘాట్",
    "సమీప ఘాట్",
    "daggarlo unna ghat",
    "daggara ghat",
    "नजदीकी घाट",
    "पास के घाट",
    "पास वाला घाट",
    "निकटतम घाट",
    "najdeeki ghat",
    "paas wala ghat",
]

SOURCE_CUES = [
    "from ",
    "i am at ",
    "i am near ",
    "i'm near ",
    "i'm at ",
    "near ",
    "at ",
    "starting from ",
    "నేను ",
    "దగ్గర",
    "నుండి",
    "నుంచి",
    "nenu ",
    "daggara",
    "nundi",
    "nunchi",
    "मैं ",
    "के पास",
    "से ",
    "ke paas",
    "main ",
]

DEST_CUES = [
    "to ",
    "go to ",
    "want to go",
    "visit ",
    "reach ",
    "towards ",
    "కి వెళ్లాలి",
    "కు వెళ్లాలి",
    "వెళ్లాలి",
    "వెళ్ళాలి",
    "వెళ్ళాలనుకుంటున్నాను",
    "ki vellali",
    "ku vellali",
    "vellali",
    "velali",
    "जाना है",
    "जाना चाहता",
    "जाना चाहती",
    "तक ",
    "jana hai",
    "jaana hai",
]


@dataclass
class LocationMatch:
    location: Location
    start: int
    end: int
    matched_len: int


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def detect_query_language(query: str, fallback_lang: str = "en") -> str:
    """Detect Telugu, Hindi, or English from Unicode script or common romanized cues."""
    if re.search(r"[\u0C00-\u0C7F]", query or ""):
        return "te"
    if re.search(r"[\u0900-\u097F]", query or ""):
        return "hi"
    norm = _normalize(query)
    if any(w in norm for w in ("vellali", "velali", "nenu ", "daggarlo", "unnayi", "ekkadiki", "bussulu")):
        return "te"
    if any(w in norm for w in ("jana hai", "jaana hai", "ke paas", "mujhe ", "kahan ", "batao")):
        return "hi"
    return fallback_lang if fallback_lang in ("en", "te", "hi") else "en"


def _find_location_matches(text: str, locations: list[Location]) -> list[LocationMatch]:
    norm = _normalize(text)
    candidates: list[LocationMatch] = []

    for loc in locations:
        terms = list(LOCATION_ALIASES.get(loc.code, []))
        terms.extend([loc.name_en.lower(), loc.name_te.lower(), loc.code.lower()])
        # Strip parenthetical parts like "(Rajamahendravaram)" or "(RJY)"
        base_en = re.sub(r"\([^)]*\)", "", loc.name_en).strip().lower()
        if base_en:
            terms.append(base_en)

        best_match: LocationMatch | None = None
        for term in set(t.strip() for t in terms if t and len(t.strip()) >= 3):
            idx = norm.find(term)
            if idx != -1:
                if best_match is None or len(term) > best_match.matched_len:
                    best_match = LocationMatch(
                        location=loc,
                        start=idx,
                        end=idx + len(term),
                        matched_len=len(term),
                    )
        if best_match:
            candidates.append(best_match)

    # Sort longest match first, then earliest position; remove overlapping shorter matches
    candidates.sort(key=lambda m: (-m.matched_len, m.start))
    kept: list[LocationMatch] = []
    for m in candidates:
        overlaps = any(not (m.end <= k.start or m.start >= k.end) for k in kept)
        if not overlaps:
            kept.append(m)

    kept.sort(key=lambda m: m.start)
    return kept


def _has_any(norm: str, patterns: list[str]) -> bool:
    return any(p in norm for p in patterns)


def _score_role_near_match(norm: str, m: LocationMatch) -> tuple[int, int]:
    """Return (source_score, dest_score) based on cues immediately before/after the match."""
    before = norm[max(0, m.start - 24) : m.start]
    after = norm[m.end : min(len(norm), m.end + 24)]
    src_score = sum(1 for c in SOURCE_CUES if c in before or c in after)
    dst_score = sum(1 for c in DEST_CUES if c in before or c in after)
    return src_score, dst_score


def parse_voice_intent(
    db: Session,
    *,
    query: str,
    explicit_origin_id: int | None = None,
    explicit_dest_id: int | None = None,
) -> dict:
    """Parse pilgrim natural-language query into origin/dest Location IDs or clarification/GPS steps."""
    locations = db.query(Location).filter(Location.is_active.is_(True)).all()
    locs_by_id = {l.location_id: l for l in locations}
    norm = _normalize(query)

    wants_current_loc = _has_any(norm, CURRENT_LOC_PATTERNS)
    wants_nearest_ghat = _has_any(norm, NEAREST_GHAT_PATTERNS)
    matches = _find_location_matches(norm, locations)

    origin_loc = locs_by_id.get(explicit_origin_id) if explicit_origin_id else None
    dest_loc = locs_by_id.get(explicit_dest_id) if explicit_dest_id else None
    needs_gps = False

    if not origin_loc and not dest_loc:
        if len(matches) >= 2:
            m1, m2 = matches[0], matches[1]
            s1, d1 = _score_role_near_match(norm, m1)
            s2, d2 = _score_role_near_match(norm, m2)
            # Flip only if cues strongly indicate m2 is source and m1 is destination
            if (d1 > s1 and s2 > d2) or (d1 > 0 and s1 == 0 and s2 > 0 and d2 == 0):
                origin_loc, dest_loc = m2.location, m1.location
            else:
                origin_loc, dest_loc = m1.location, m2.location
        elif len(matches) == 1:
            m = matches[0]
            if wants_current_loc:
                needs_gps = True
                dest_loc = m.location
            else:
                s_score, d_score = _score_role_near_match(norm, m)
                if s_score > d_score:
                    origin_loc = m.location
                else:
                    dest_loc = m.location
        else:
            if wants_current_loc:
                needs_gps = True
    elif origin_loc and not dest_loc and matches:
        for m in matches:
            if m.location.location_id != origin_loc.location_id:
                dest_loc = m.location
                break
    elif dest_loc and not origin_loc:
        if wants_current_loc:
            needs_gps = True
        elif matches:
            for m in matches:
                if m.location.location_id != dest_loc.location_id:
                    origin_loc = m.location
                    break

    return {
        "origin_loc": origin_loc,
        "dest_loc": dest_loc,
        "needs_gps": needs_gps,
        "wants_nearest_ghat": wants_nearest_ghat,
        "locations": locations,
    }


def resolve_nearest_ghat(locations: list[Location], lat: float, lng: float) -> Location | None:
    ghats = [l for l in locations if l.location_type == "GHAT"]
    if not ghats:
        return None
    return min(ghats, key=lambda g: haversine_km(lat, lng, g.lat, g.lng))


def build_voice_prompt(key: str, lang: str, **kwargs) -> str:
    """Return localized natural-language guidance for voice/text UI & TTS."""
    loc_name = kwargs.get("loc_name", "")
    dest_name = kwargs.get("dest_name", "")

    messages = {
        "need_gps": {
            "en": "Please allow location access so I can find the nearest bus stop and ghat for you.",
            "te": "మీ సమీప బస్ స్టాప్ మరియు ఘాట్ తెలుసుకోవడానికి దయచేసి లొకేషన్ అనుమతి ఇవ్వండి.",
            "hi": "आपके पास का बस स्टॉप और घाट खोजने के लिए कृपया लोकेशन की अनुमति दें।",
        },
        "need_origin": {
            "en": f"I understood you want to go to {dest_name}. Please tell me your current ghat or location, or allow GPS access.",
            "te": f"మీరు {dest_name} కు వెళ్లాలనుకుంటున్నారని అర్థమైంది. దయచేసి మీరు ఇప్పుడు ఎక్కడ ఉన్నారో చెప్పండి లేదా GPS ఉపయోగించండి.",
            "hi": f"मैं समझ गया कि आप {dest_name} जाना चाहते हैं। कृपया बताएं कि आप अभी कहाँ हैं, या GPS की अनुमति दें।",
        },
        "need_destination": {
            "en": f"I understood you are near {loc_name}. Which ghat or destination would you like to visit?",
            "te": f"మీరు {loc_name} దగ్గర ఉన్నారని అర్థమైంది. మీరు ఏ ఘాట్ లేదా గమ్యస్థానానికి వెళ్లాలనుకుంటున్నారు?",
            "hi": f"मैं समझ गया कि आप {loc_name} के पास हैं। आप किस घाट या स्थान पर जाना चाहते हैं?",
        },
        "clarify": {
            "en": "I could not clearly understand your starting point and destination. Please say both locations, for example: I am near Kotilingala Ghat and want to go to Pushkar Ghat.",
            "te": "మీరు ఎక్కడి నుండి ఎక్కడికి వెళ్లాలనుకుంటున్నారో స్పష్టంగా అర్థం కాలేదు. దయచేసి మళ్లీ చెప్పండి, ఉదాహరణకు: నేను కోటిలింగాల ఘాట్ దగ్గర ఉన్నాను, పుష్కర ఘాట్ కి వెళ్లాలి.",
            "hi": "मैं आपका शुरुआती स्थान और गंतव्य स्पष्ट रूप से नहीं समझ सका। कृपया फिर से बोलें, जैसे: मैं कोटिलिंगाला घाट के पास हूँ और पुष्कर घाट जाना है।",
        },
    }
    return messages[key].get(lang, messages[key]["en"])


def _loc_field(loc, field: str, default: str = "") -> str:
    if loc is None:
        return default
    if isinstance(loc, dict):
        return loc.get(field, default)
    return getattr(loc, field, default)


def build_spoken_summary(discovery: dict, lang: str) -> str:
    """Build a natural spoken & readable summary strictly from actual backend discovery output."""
    orig = discovery.get("origin")
    dest = discovery.get("destination")
    orig_name = _loc_field(orig, "name_te" if lang == "te" else "name_en", "")
    dest_name = _loc_field(dest, "name_te" if lang == "te" else "name_en", "")
    buses = discovery.get("available_buses") or []
    conn_status = discovery.get("connection_status", "NO_SERVICE")

    if conn_status == "SAME_LOCATION":
        if lang == "te":
            return f"మీ ప్రారంభ స్థానం మరియు గమ్యస్థానం రెండూ {orig_name} గా ఉన్నాయి. దయచేసి వేరే గమ్యస్థానాన్ని చెప్పండి."
        if lang == "hi":
            return f"आपका शुरुआती स्थान और गंतव्य दोनों {orig_name} हैं। कृपया कोई दूसरा गंतव्य बताएं।"
        return f"Your starting location and destination are both {orig_name}. Please specify a different destination."

    if not buses or conn_status == "NO_SERVICE":
        if lang == "te":
            return f"{orig_name} నుండి {dest_name} కు ప్రస్తుతం నేరుగా లేదా కనెక్టింగ్ బస్సు సేవలు అందుబాటులో లేవు."
        if lang == "hi":
            return f"{orig_name} से {dest_name} के लिए अभी कोई सीधी या कनेक्टिंग बस सेवा उपलब्ध नहीं है।"
        return f"No direct or connecting bus service is currently available from {orig_name} to {dest_name}."

    top = buses[0]
    eta_txt_en = f"in {top['eta_minutes']} minutes" if top.get("eta_minutes") is not None else "shortly (GPS pending)"
    eta_txt_te = f"{top['eta_minutes']} నిమిషాల్లో" if top.get("eta_minutes") is not None else "త్వరలో (GPS పెండింగ్)"
    eta_txt_hi = f"{top['eta_minutes']} मिनट में" if top.get("eta_minutes") is not None else "जल्द ही (GPS प्रतीक्षारत)"

    dist_en = f"{top['distance_to_boarding_km']} km away" if top.get("distance_to_boarding_km") is not None else "nearby"
    dist_te = f"{top['distance_to_boarding_km']} కి.మీ దూరంలో" if top.get("distance_to_boarding_km") is not None else "సమీపంలో"
    dist_hi = f"{top['distance_to_boarding_km']} किमी दूर" if top.get("distance_to_boarding_km") is not None else "पास में"

    occ_label = (top.get("occupancy_status") or "PARTIALLY_EMPTY").replace("_", " ").lower()
    seats_free = top.get("available_seats", 0)
    journey_min = top.get("expected_journey_min", "")

    if conn_status == "TRANSFER":
        note = top.get("transfer_note") or ""
        if lang == "te":
            return (
                f"{orig_name} నుండి {dest_name} కు నేరుగా బస్సు లేదు. కనెక్టింగ్ బస్సు {top['fleet_code']} "
                f"{top['boarding_station']} వద్ద {eta_txt_te} వస్తుంది ({dist_te}). {note}."
            )
        if lang == "hi":
            return (
                f"{orig_name} से {dest_name} के लिए सीधी बस नहीं है। कनेक्टिंग बस {top['fleet_code']} "
                f"{top['boarding_station']} पर {eta_txt_hi} आएगी ({dist_hi})। {note}."
            )
        return (
            f"No direct bus from {orig_name} to {dest_name}. Connecting bus {top['fleet_code']} arrives at "
            f"{top['boarding_station']} {eta_txt_en} ({dist_en}). {note}."
        )

    if lang == "te":
        return (
            f"{orig_name} నుండి {dest_name} కు {len(buses)} బస్సు సేవలు అందుబాటులో ఉన్నాయి. "
            f"బస్సు {top['fleet_code']} ({top['route_code']}) {top['boarding_station']} వద్ద {eta_txt_te} వస్తుంది "
            f"({dist_te}). {seats_free} సీట్లు ఖాళీగా ఉన్నాయి. ప్రయాణ సమయం సుమారు {journey_min} నిమిషాలు."
        )
    if lang == "hi":
        return (
            f"{orig_name} से {dest_name} के लिए {len(buses)} बस सेवाएं उपलब्ध हैं। "
            f"बस {top['fleet_code']} ({top['route_code']}) {top['boarding_station']} पर {eta_txt_hi} आएगी "
            f"({dist_hi})। {seats_free} सीटें खाली हैं। यात्रा का समय लगभग {journey_min} मिनट है।"
        )
    return (
        f"Found {len(buses)} bus service(s) from {orig_name} to {dest_name}. "
        f"Bus {top['fleet_code']} on route {top['route_code']} arrives at {top['boarding_station']} {eta_txt_en} "
        f"({dist_en}). Occupancy is {occ_label} with {seats_free} seats free. Estimated journey time is {journey_min} minutes."
    )
