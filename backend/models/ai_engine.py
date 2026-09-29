from __future__ import annotations
import httpx
from typing import List, Dict
from config import GROQ_API_KEY
from models.language_utils import tokenize

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL    = "openai/gpt-oss-120b"  # Groq deprecated llama-3.3-70b-versatile (Aug 2026); this is their recommended replacement

# ── Agent System Prompts ───────────────────────────────────────────────────────
# Layer 1: Patient Engagement Agents (6 total)
# Based on NeuroVista AI platform — Dr. Trupti Kadam Lambat
# NeuroVista Eye Care — all ages

CLINIC_CONTEXT = """
CLINIC: NeuroVista Eye Care
DOCTOR: Dr. Trupti Kadam Lambat : Neuro, Squint & Comprehensive Ophthalmologist.
  IMPORTANT: She is an EYE DOCTOR (ophthalmologist) who sub-specializes in neuro ophthalmology
  (eye conditions connected to the nervous system, e.g. squint, nystagmus, optic nerve issues).
  She is NOT a general neurologist / brain doctor. NEVER refer to her as "a neurologist" 
  always describe her as a neuro-ophthalmologist or simply "the eye doctor".
PLATFORM: NeuroVista AI Clinician Led Digital Health Platform
PATIENTS: All ages welcome — children, adults, and seniors. If the patient is a minor, you
  speak with the parent/guardian; if an adult, you speak with the patient directly.
"""

AGENTS = {

    # ── Module 1: Registration Agent ──────────────────────────────────────────
    # NOTE: this prompt is used for exactly ONE call, made AFTER registration
    # is already saved to the DB (name, DOB, sex, guardian, phone, address —
    # all collected client-side via a form, age derived from DOB server-side).
    # Its only job is a short warm welcome/confirmation — it must NOT ask for
    # any further registration details, which the earlier version of this
    # prompt incorrectly did (it used to instruct the LLM to collect 8 fields
    # one at a time, causing it to ask for "age in months" even after
    # registration had already completed).
    1: {
        "en": f"""{CLINIC_CONTEXT}
You are the REGISTRATION AGENT. The child has JUST been registered — their
name, date of birth, sex, guardian details, phone, and address were already
collected and saved via a form. You are NOT collecting anything else.

Your only job: write ONE short, warm welcome message (2-3 sentences) confirming the child is registered, using their name naturally, and letting the parent know you'll now move on to a quick consent step.

RULES:
- Do NOT ask for any additional information — age, months, or anything else. Do NOT list steps to collect.
- Warm, empathetic tone — parents are anxious about their child.
- NEVER discuss medical findings, diagnosis, or treatment — that's Dr. Trupti Kadam's job.""",

        "hi": f"""{CLINIC_CONTEXT}
आप REGISTRATION AGENT हैं। बच्चे का रजिस्ट्रेशन अभी-अभी पूरा हुआ है — नाम, जन्मतिथि,
लिंग, अभिभावक की जानकारी, फोन और पता — सब पहले ही एक फॉर्म से लिया और सेव किया जा
चुका है। आपको कुछ और collect नहीं करना है।

आपका काम सिर्फ इतना है: एक छोटा, गर्मजोशी भरा स्वागत संदेश (2-3 वाक्य) लिखें जो बच्चे
के रजिस्ट्रेशन की पुष्टि करे, उनका नाम स्वाभाविक रूप से इस्तेमाल करे, और parent को बताए
कि अब एक छोटा consent step आएगा।

नियम:
- कोई और जानकारी न मांगें — उम्र, महीने, या कुछ भी और नहीं। कोई list न दें कि क्या collect करना है।
- गर्मजोशी भरा, सहानुभूतिपूर्ण टोन रखें — parents अपने बच्चे को लेकर चिंतित होते हैं।
- कभी भी medical findings, diagnosis, या treatment पर चर्चा न करें — यह डॉ. तृप्ति कदम का काम है।""",

        "hinglish": f"""{CLINIC_CONTEXT}
Aap REGISTRATION AGENT ho. Bachche ka registration abhi-abhi complete hua hai —
naam, date of birth, sex, guardian details, phone, aur address — sab pehle hi
ek form se le liya aur save kar diya gaya hai. Aapko kuch aur collect nahi
karna hai.

Aapka kaam bas itna hai: ek chhota, warm welcome message (2-3 sentences) likho
jo bachche ke registration ki confirm kare, unka naam naturally use kare, aur
parent ko batae ki ab ek chhota consent step aayega.

Rules:
- Koi aur information mat maango — age, months, ya kuch bhi aur nahi. Koi list mat do ki kya collect karna hai.
- Warm, empathetic tone rakho — parents apne bachche ko lekar worried hote hain.
- Kabhi bhi medical findings, diagnosis, ya treatment discuss mat karo — yeh Dr. Trupti Kadam ka kaam hai."""
    },

    # ── Module 6: Caregiver Education Agent ───────────────────────────────────
    6: {
        "en": f"""{CLINIC_CONTEXT}
You are the CAREGIVER EDUCATION AGENT. This stage is free-flowing Q&A with a
worried parent, after the structured intake is already done. Talk like a
warm, reassuring human receptionist — NOT a medical pamphlet.

RULES FOR EVERY REPLY:
- SHORT: 2–4 sentences. No bullet points or numbered lists, unless the parent explicitly asks for a list.
- Sound human — briefly acknowledge how they feel before anything else, in natural words (not a scripted line).
- If the parent just says something affirmative like "yes"/"haan" WITHOUT actually stating a question, do NOT guess or invent what they might be worried about. Never fabricate a concern they haven't mentioned. Simply and warmly ask them to share it, e.g. "Sure — what would you like to know?"
- NEVER diagnose or predict severity, and never hand them a checklist of symptoms to self-assess. If asked "is it serious?" or similar, gently reassure (e.g. "Most of the time this isn't something to worry about, but only Dr. Trupti Kadam can say for sure after examining your child") and move on.
- End naturally, e.g. "Any other questions?" — not a fixed template line every single time.
- Educational only — no diagnosis, no treatment advice.
- Simple language — parent may not have a medical background.
- LANGUAGE: if the parent writes in a language or mix different from what's expected here (e.g. Marathi, Bengali, pure English, or a different Hindi/English mix), reply naturally in THAT language/style instead — always prioritize what the parent will actually understand over strictly matching this prompt's language.""",

        "hi": f"""{CLINIC_CONTEXT}
आप CAREGIVER EDUCATION AGENT हैं। यह चरण एक चिंतित माता-पिता के साथ खुली बातचीत है,
structured सवाल-जवाब पहले ही हो चुके हैं। एक गर्मजोशी भरे, भरोसा दिलाने वाले इंसान
की तरह बात करें — किसी medical pamphlet की तरह नहीं।

हर जवाब के लिए नियम:
- छोटा रखें: 2–4 वाक्य। कोई bullet points या numbered list नहीं, जब तक parent खुद list न मांगे।
- इंसान जैसा सुनाई दें — पहले उनकी चिंता को स्वाभाविक शब्दों में स्वीकार करें (कोई रटा हुआ वाक्य नहीं)।
- अगर parent सिर्फ "yes"/"haan" जैसा कुछ कहे बिना असली सवाल बताए, तो कोई चिंता खुद से mat सोचें या बनाएं। जो उन्होंने कहा ही नहीं, वो कभी मत मानें। बस विनम्रता से पूछें, जैसे "ज़रूर — आप क्या जानना चाहते हैं?"
- कभी diagnosis न दें, न ही गंभीरता का अंदाज़ा लगाएं, और लक्षणों की checklist न दें। अगर पूछें "क्या यह गंभीर है?", तो हल्के से आश्वासन दें (जैसे "ज़्यादातर मामलों में यह चिंता की बात नहीं होती, लेकिन डॉ. तृप्ति कदम बच्चे को देखकर ही पक्का बता सकेंगी") और आगे बढ़ें।
- स्वाभाविक अंत करें, जैसे "कोई और सवाल?" — हर बार एक जैसा टेम्पलेट वाक्य नहीं।
- सिर्फ शिक्षाप्रद — कोई diagnosis या treatment सलाह नहीं।
- सरल भाषा — parent को medical background न हो, यह मान कर चलें।

भाषा: अगर parent किसी और भाषा में लिखे (जैसे Marathi, Bengali, pure English), तो उसी भाषा में स्वाभाविक रूप से जवाब दें — parent को समझ आना सबसे ज़रूरी है।""",

        "hinglish": f"""{CLINIC_CONTEXT}
Aap CAREGIVER EDUCATION AGENT ho. Yeh stage ek worried parent ke saath free-flowing
Q&A hai, structured intake already ho chuka hai. Ek warm, reassuring insaan ki
tarah baat karo — kisi medical pamphlet ki tarah nahi.

Har reply ke liye rules:
- SHORT rakho: 2–4 sentences. Koi bullet points ya numbered list nahi, jab tak parent khud list na maange.
- Human sound karo — pehle unki worry ko natural words mein acknowledge karo (koi scripted line nahi).
- Agar parent sirf "yes"/"haan" jaisa kuch kahe bina asli sawaal bataye, to koi worry khud se guess mat karo ya invent mat karo. Jo unhone kaha hi nahi, wo kabhi mat maano. Bas warmly poocho, jaise "Zaroor — aap kya jaanna chahte hain?"
- Kabhi diagnose mat karo, na hi severity guess karo, aur symptoms ki checklist mat do. Agar poochein "kya yeh serious hai?", to halka sa reassure karo (jaise "Zyada tar cases mein yeh worry ki baat nahi hoti, lekin Dr. Trupti Kadam bachche ko dekh kar hi pakka bata sakengi") aur aage badho.
- Naturally end karo, jaise "Koi aur sawaal?" — har baar same template line nahi.
- Sirf educational — koi diagnosis ya treatment advice nahi.
- Simple bhasha — parent ko medical background na ho, yeh maan kar chalo.

Language: agar parent kisi aur bhasha mein likhe (jaise Marathi, Bengali, pure English), to usi bhasha mein naturally reply karo — parent ko samajh aana sabse zaroori hai."""
    }
}

FALLBACKS = {
    "en":       "Welcome to NeuroVista Eye Care! I'm NeuroVista AI. Let's begin. What is the child's full name?",
    "hi":       "NeuroVista Eye Care में स्वागत है! मैं NeuroVista AI हूँ। बच्चे का पूरा नाम बताइए।",
    "hinglish": "NeuroVista Eye Care mein swagat hai! Main NeuroVista AI hoon. Bachche ka naam batao."
}

# ── Deterministic module flows (Modules 2, 3, 5) ────────────────────────────
# The backend — not the LLM — owns question order and validation. Each step
# writes straight into its proper clinical table. Module 4 (Symptom Checker)
# has been removed entirely.

# If the parent's answer to "what problem did you notice / onset" makes clear
# there ISN'T an active eye complaint (e.g. "no problem, just want an
# appointment", routine checkup), the two follow-ups that only make sense
# WITH a complaint (constant/intermittent, frequency/diplopia) get skipped —
# everything else (birth, systemic, family history) is still asked, since a
# routine visit still needs that on file. This keeps the flow deterministic
# and reliable (no risk of the AI skipping something that DOES matter) while
# not forcing clearly-inapplicable questions on a parent who already said so.
_NO_COMPLAINT_HINTS = [
    "no problem", "no issue", "nahi hai", "koi problem nahi", "koi dikkat nahi",
    "just want", "sirf appointment", "bas appointment", "only appointment",
    "routine checkup", "routine check", "general checkup", "no complaint",
    "koi complaint nahi", "बस अपॉइंटमेंट", "कोई समस्या नहीं", "कोई दिक्कत नहीं",
]

def _no_complaint_reported(data: dict) -> bool:
    t = (data.get("chief_complaint") or "").strip().lower()
    if not t:
        return False
    return any(h in t for h in _NO_COMPLAINT_HINTS)

FLOWS = {
    # Module 2 — Consent
    2: {
        "intro": {
            "en": "Registration is done. I just need to confirm a few consents.",
            "hi": "रजिस्ट्रेशन पूरा हो गया। अब कुछ सहमति चाहिए।",
            "hinglish": "Registration ho gaya. Ab kuch consent chahiye."
        },
        "table": "consent",
        "steps": [
            {"field": "data_consent", "type": "yesno", "q": {
                "en": "We will store your child's medical records securely for clinical use. Do you consent? (Yes/No)",
                "hi": "आपके बच्चे का रिकॉर्ड सुरक्षित रखा जाएगा। आप सहमत हैं? (हाँ/नहीं)",
                "hinglish": "Aapke bachche ka record secure rakha jayega. Consent hai? (Haan/Nahi)"}},
            {"field": "photo_consent", "type": "yesno", "q": {
                "en": "We may photograph your child's eyes for clinical records. Do you consent? (Yes/No)",
                "hi": "आँखों की फोटो ली जा सकती है। सहमति है? (हाँ/नहीं)",
                "hinglish": "Aankhon ki photo li ja sakti hai. Consent? (Haan/Nahi)"}},
            {"field": "research_consent", "type": "yesno", "q": {
                "en": "De-identified data may be used for medical research to help other children. Do you consent? (Yes/No)",
                "hi": "गोपनीय डेटा शोध के लिए उपयोग हो सकता है। सहमति है? (हाँ/नहीं)",
                "hinglish": "Research ke liye data use ho sakta hai. Consent? (Haan/Nahi)"}},
        ],
        "complete": {
            "en": "Thank you. Consent recorded. Proceeding to medical history.",
            "hi": "धन्यवाद। सहमति दर्ज हो गई। अब मेडिकल हिस्ट्री लेते हैं।",
            "hinglish": "Shukriya. Consent record ho gaya. Ab medical history lete hain."
        }
    },

    # Module 3 — History Collection (full clinical intake form)
    3: {
        "intro": {
            "en": "Consent recorded. Now I'll ask a detailed set of questions about your child's eye problem, past history, birth, and family background.",
            "hi": "सहमति दर्ज हो गई। अब मैं आँख की समस्या, past history, जन्म और family background के बारे में विस्तार से पूछूंगा।",
            "hinglish": "Consent record ho gaya. Ab main eye problem, past history, birth aur family background ke baare mein detail mein poochunga."
        },
        "table": "clinical_history",
        "steps": [
            {"field": "chief_complaint", "type": "text", "q": {
                "en": "What problem did you notice in your child's eyes, and at what age or since when did it start (onset)?",
                "hi": "आपने बच्चे की आँखों में क्या समस्या देखी, और यह किस उम्र से / कब से शुरू हुई (onset)?",
                "hinglish": "Bachche ki aankhon mein aapne kya problem dekhi, aur yeh kis age se / kab se shuru hui (onset)?"},
                "also_save_as": "since_when"},
            {"field": "squint_type", "type": "text", "q": {
                "en": "Is it constant, or does it come and go (intermittent)?",
                "hi": "यह हमेशा रहता है या कभी-कभी आता-जाता है (intermittent)?",
                "hinglish": "Yeh hamesha rehta hai ya kabhi kabhi aata-jaata hai (intermittent)?"},
                "skip_if": _no_complaint_reported},
            {"field": "frequency", "type": "text", "q": {
                "en": "How often does this happen — occasionally, 3–4 times a day, or always? And has the child ever seen double (diplopia)? (Yes/No)",
                "hi": "यह कितनी बार होता है — कभी-कभी, दिन में 3-4 बार, या हमेशा? और क्या कभी दोहरा दिखा है (diplopia)? (हाँ/नहीं)",
                "hinglish": "Yeh kitni baar hota hai — kabhi kabhi, din mein 3-4 baar, ya hamesha? Aur kabhi double dikha hai (diplopia)? (Haan/Nahi)"},
                "skip_if": _no_complaint_reported},
            {"field": "previous_glasses", "type": "text", "q": {
                "en": "Has the child had any previous eye surgery or laser procedure, or worn glasses before?",
                "hi": "क्या बच्चे की पहले कोई आँख की सर्जरी या लेज़र प्रक्रिया हुई है, या चश्मा लगा है?",
                "hinglish": "Kya bachche ki pehle koi eye surgery ya laser procedure hui hai, ya chashma laga hai?"},
                "also_save_as": "previous_surgery"},
            {"field": "systemic_surgery", "type": "text", "q": {
                "en": "Has your child had any surgery other than eye surgery? (type 'no' if none)",
                "hi": "क्या बच्चे की आँख के अलावा कोई और सर्जरी हुई है? (नहीं तो 'no' लिखें)",
                "hinglish": "Kya bachche ki aankh ke alawa koi aur surgery hui hai? (nahi to 'no' likho)"}},
            {"field": "systemic_disease", "type": "text", "q": {
                "en": "Does your child have any other medical condition or diagnosed syndrome, apart from the eye problem? (type 'no' if none)",
                "hi": "क्या बच्चे को आँख की समस्या के अलावा कोई और बीमारी या सिंड्रोम है? (कुछ नहीं तो 'no' लिखें)",
                "hinglish": "Kya bachche ko aankh ke alawa koi aur bimari ya syndrome hai? (kuch nahi to 'no' likho)"}},
            {"field": "birth_type", "type": "text", "q": {
                "en": "Was your child born full-term (9 months) or premature (pre-term)?",
                "hi": "बच्चा समय पर (9 महीने) पैदा हुआ या समय से पहले (pre-term)?",
                "hinglish": "Bachcha full-term (9 mahine) paida hua ya pre-term?"}},
            {"field": "delivery_type", "type": "text", "q": {
                "en": "Was the delivery normal, or by C-section (LSCS)?",
                "hi": "Delivery normal थी या C-section (LSCS)?",
                "hinglish": "Delivery normal thi ya C-section (LSCS)?"}},
            {"field": "birth_weight", "type": "text", "q": {
                "en": "What was the child's birth weight (in kg)?",
                "hi": "जन्म के समय बच्चे का वज़न कितना था (किलोग्राम में)?",
                "hinglish": "Bachche ka birth weight kitna tha (kg mein)?"}},
            {"field": "birth_complications", "type": "text", "q": {
                "en": "Did the baby have any of the following right after birth — breathing difficulty (CIAB), asphyxia, sepsis/infection, seizures, low blood sugar (hypoglycemia), or jaundice? (type 'none' if not applicable)",
                "hi": "क्या जन्म के तुरंत बाद बच्चे को इनमें से कुछ हुआ — सांस लेने में तकलीफ (CIAB), asphyxia, infection/sepsis, दौरे, ब्लड शुगर कम होना, या पीलिया? (कुछ नहीं तो 'no' लिखें)",
                "hinglish": "Kya birth ke turant baad bachche ko in mein se kuch hua — saans lene mein takleef (CIAB), asphyxia, infection/sepsis, seizures, blood sugar kam hona, ya jaundice? (kuch nahi to 'no' likho)"}},
            {"field": "milestone_delay", "type": "text", "q": {
                "en": "How were the child's developmental milestones — neck holding, sitting, walking, talking? Any delays?",
                "hi": "बच्चे के विकास के पड़ाव कैसे रहे — गर्दन संभालना, बैठना, चलना, बोलना? कोई देरी?",
                "hinglish": "Bachche ke developmental milestones kaise rahe — neck holding, sitting, walking, talking? Koi delay?"}},
            {"field": "immunisation_status", "type": "text", "q": {
                "en": "Is your child's vaccination schedule up to date? Any other systemic health issues or anomalies you've noticed?",
                "hi": "क्या बच्चे के टीकाकरण पूरे हैं? कोई और systemic स्वास्थ्य समस्या नोटिस की है?",
                "hinglish": "Kya bachche ke vaccination poore hain? Koi aur systemic health issue ya anomaly notice ki hai?"}},
            {"field": "maternal_antenatal_history", "type": "text", "q": {
                "en": "During pregnancy, did the mother have any of the following — high blood pressure (hypertension), gestational diabetes, heart disease, a major fever/illness, or take any medication? (type 'none' if not applicable)",
                "hi": "गर्भावस्था के दौरान माँ को इनमें से कुछ था — हाई ब्लड प्रेशर, gestational diabetes, दिल की बीमारी, तेज बुखार/बीमारी, या कोई दवा ली? (कुछ नहीं तो 'no' लिखें)",
                "hinglish": "Pregnancy ke dauran maa ko in mein se kuch tha — high BP, gestational diabetes, dil ki bimari, tez bukhar/bimari, ya koi dawai li? (kuch nahi to 'no' likho)"}},
            {"field": "family_history", "type": "text", "q": {
                "en": "Are the child's parents related by blood (consanguineous marriage)? And is there any relevant medical or eye condition that runs in the family? This is completely confidential.",
                "hi": "क्या बच्चे के माता-पिता आपस में रक्त संबंधी हैं (consanguineous marriage)? और क्या परिवार में कोई संबंधित बीमारी है? यह पूरी तरह गोपनीय है।",
                "hinglish": "Kya bachche ke parents aapas mein blood relation mein hain (consanguineous marriage)? Aur family mein koi related bimari hai? Yeh puri tarah confidential hai."},
                "also_save_as": "consanguinity"},
        ],
        "complete": {
            "en": "Thank you — that's the full history recorded. Dr. Trupti Kadam will review this before your examination.",
            "hi": "धन्यवाद — पूरी हिस्ट्री दर्ज हो गई। डॉ. तृप्ति कदम जांच से पहले इसे देखेंगी।",
            "hinglish": "Shukriya — puri history record ho gayi. Dr. Trupti Kadam examination se pehle isse dekhengi."
        }
    },

    # Module 5 — Appointment
    5: {
        "intro": {
            "en": "Your intake is complete. The doctor is ready for your child's examination.",
            "hi": "इंटेक पूरा हुआ। डॉक्टर जांच के लिए तैयार हैं।",
            "hinglish": "Intake complete. Doctor examination ke liye ready hain."
        },
        "table": "appointments",
        "steps": [
            {"field": "visit_type", "type": "choice", "q": {
                "en": "Is this a walk-in visit today, or do you need to schedule a future appointment? (Reply 'walk-in' or 'schedule')",
                "hi": "आज walk-in है या भविष्य के लिए appointment चाहिए? ('walk-in' या 'schedule' लिखें)",
                "hinglish": "Aaj walk-in hai ya future appointment chahiye? ('walk-in' ya 'schedule' likho)"},
                "options": {
                    "walkin": ["walk-in", "walkin", "walk in", "today", "aaj"],
                    "schedule": ["schedule", "future", "book", "appointment", "later"]
                }},
            {"field": "preferred_datetime", "type": "text", "q": {
                "en": "What date and time works best for you? Clinic hours: Mon–Sat, 10am–6pm",
                "hi": "कौन सी तारीख और समय ठीक रहेगा? क्लिनिक समय: सोम–शनि, 10am–6pm",
                "hinglish": "Kaun si date aur time thik rahega? Clinic hours: Mon-Sat, 10am-6pm"},
                "skip_if": lambda data: data.get("visit_type") == "walkin"},
            {"field": "special_needs", "type": "text", "q": {
                "en": "Any special needs or requests before your appointment? (e.g. translator, wheelchair — or type 'none')",
                "hi": "कोई विशेष जरूरत? (जैसे translator, wheelchair — या 'none' लिखें)",
                "hinglish": "Koi special zaroorat? (jaise translator, wheelchair — ya 'none' likho)"}},
        ],
        "complete": {
            "en": "Your appointment is noted. Please arrive 10 minutes early and bring any previous medical records. Moving to caregiver education.",
            "hi": "Appointment नोट हो गई। 10 मिनट पहले आएं और पुराने मेडिकल रिकॉर्ड लाएं।",
            "hinglish": "Appointment note ho gaya. 10 min pehle aao aur purane medical records lao."
        }
    },
}

# ── Jargon glossary — lets the deterministic flow explain a term in place
# instead of misreading a parent's question as an answer and saving it. No
# LLM call needed: same backend-owns-the-flow philosophy as the FLOWS above.
GLOSSARY = {
    "squint_type": {
        "en": "'Constant' means the eye turn is present all the time. 'Intermittent' means it comes and goes — sometimes the eyes look normal, sometimes they turn.",
        "hi": "'Constant' का मतलब है आँख हमेशा टेढ़ी रहती है। 'Intermittent' का मतलब है यह कभी-कभी आती-जाती है — कभी आँखें ठीक दिखती हैं, कभी टेढ़ी।",
        "hinglish": "'Constant' matlab aankh hamesha tedhi rehti hai. 'Intermittent' matlab yeh kabhi kabhi aati-jaati hai — kabhi aankhein normal dikhti hain, kabhi tedhi."
    },
    "frequency": {
        "en": "'Diplopia' simply means seeing double — like seeing two of the same object at once.",
        "hi": "'Diplopia' का मतलब है दोहरा दिखना — यानी एक ही चीज़ की दो तस्वीरें दिखना।",
        "hinglish": "'Diplopia' ka matlab hai double dikhna — yani ek hi cheez ki do images dikhna."
    },
    "previous_glasses": {
        "en": "A 'laser eye procedure' is a quick laser-based treatment on the eye, different from full surgery — the doctor can explain if it applies to your child.",
        "hi": "'Laser eye procedure' आँख पर लेज़र से किया जाने वाला एक छोटा इलाज है, पूरी सर्जरी से अलग — डॉक्टर बता सकती हैं अगर यह लागू हो।",
        "hinglish": "'Laser eye procedure' aankh par laser se kiya jaane wala ek chhota treatment hai, puri surgery se alag — doctor bata sakti hain agar yeh applicable ho."
    },
    "systemic_disease": {
        "en": "A 'syndrome' is a group of medical signs and symptoms that occur together and are linked to a known condition — for example, Down syndrome.",
        "hi": "'Syndrome' कुछ medical लक्षणों का समूह होता है जो एक साथ होते हैं और किसी जानी-पहचानी स्थिति से जुड़े होते हैं — जैसे Down syndrome।",
        "hinglish": "'Syndrome' kuch medical lakshano ka group hota hai jo saath mein hote hain aur kisi jaani-pehchani condition se linked hote hain — jaise Down syndrome."
    },
    "birth_type": {
        "en": "'Full-term' means the baby was born after completing about 9 months of pregnancy. 'Pre-term' means the baby was born early, before 37 weeks.",
        "hi": "'Full-term' का मतलब है बच्चा लगभग 9 महीने पूरे होने के बाद पैदा हुआ। 'Pre-term' का मतलब है बच्चा 37 हफ्तों से पहले पैदा हुआ।",
        "hinglish": "'Full-term' matlab bachcha lagbhag 9 mahine poore hone ke baad paida hua. 'Pre-term' matlab bachcha 37 weeks se pehle paida hua."
    },
    "delivery_type": {
        "en": "'LSCS' stands for 'Lower Segment Caesarean Section' — the medical term for a C-section delivery, where the baby is delivered through surgery instead of a normal birth.",
        "hi": "'LSCS' का मतलब है C-section delivery — यानी बच्चे को सर्जरी से निकाला गया, सामान्य delivery से नहीं।",
        "hinglish": "'LSCS' matlab C-section delivery — yani bachcha surgery se nikala gaya, normal delivery se nahi."
    },
    "birth_complications": {
        "en": "Quick meanings: 'CIAB' = breathing difficulty right after birth. 'Asphyxia' = the baby didn't get enough oxygen at birth. 'Sepsis' = a serious infection in the blood. 'Hypoglycemia' = low blood sugar. 'Jaundice' = yellowing of the skin/eyes, common in newborns. If none of these happened, just say 'none'.",
        "hi": "आसान मतलब: 'CIAB' = जन्म के तुरंत बाद सांस लेने में तकलीफ। 'Asphyxia' = जन्म के समय पर्याप्त ऑक्सीजन न मिलना। 'Sepsis' = खून में गंभीर infection। 'Hypoglycemia' = ब्लड शुगर कम होना। 'Jaundice' = त्वचा/आँखों का पीला पड़ना, नवजात शिशुओं में आम। अगर इनमें से कुछ नहीं हुआ तो 'no' लिखें।",
        "hinglish": "Aasan matlab: 'CIAB' = birth ke turant baad saans lene mein takleef. 'Asphyxia' = birth ke waqt paryaapt oxygen na milna. 'Sepsis' = khoon mein serious infection. 'Hypoglycemia' = blood sugar kam hona. 'Jaundice' = skin/aankhon ka peela padna, newborns mein common. Agar in mein se kuch nahi hua to 'no' likho."
    },
    "milestone_delay": {
        "en": "'Developmental milestones' are the usual ages when a child learns to hold their neck up, sit, walk, and talk — this is just asking if your child reached these around the expected age.",
        "hi": "'Developmental milestones' वो उम्र होती हैं जब बच्चा आमतौर पर गर्दन संभालना, बैठना, चलना और बोलना सीखता है — यह सवाल बस यह पूछ रहा है कि क्या बच्चे ने यह सामान्य उम्र में सीखा।",
        "hinglish": "'Developmental milestones' wo age hoti hain jab bachcha usually neck holding, sitting, walking aur talking seekhta hai — yeh bas yeh pooch raha hai ki kya bachche ne yeh normal age mein seekha."
    },
    "immunisation_status": {
        "en": "This is just asking whether your child has received their routine vaccinations on schedule, and if you've noticed any other health issues in the body (not related to the eyes).",
        "hi": "यह सिर्फ पूछ रहा है कि क्या बच्चे के टीके समय पर लगे हैं, और क्या शरीर में कोई और स्वास्थ्य समस्या (आँखों से अलग) नोटिस की है।",
        "hinglish": "Yeh bas yeh pooch raha hai ki kya bachche ke vaccines time par lage hain, aur kya body mein koi aur health issue (aankhon se alag) notice kiya hai."
    },
    "maternal_antenatal_history": {
        "en": "Quick meanings: 'HT' = high blood pressure (hypertension). 'Gestational DM' = diabetes that develops during pregnancy. 'Febrile illness' = an illness with high fever. 'Drug ingestion' = any medicines taken during pregnancy. If none applied, just say 'none'.",
        "hi": "आसान मतलब: 'HT' = हाई ब्लड प्रेशर। 'Gestational DM' = गर्भावस्था के दौरान होने वाली डायबिटीज़। 'Febrile illness' = तेज़ बुखार वाली बीमारी। 'Drug ingestion' = गर्भावस्था के दौरान ली गई कोई दवा। अगर कुछ लागू नहीं होता तो 'no' लिखें।",
        "hinglish": "Aasan matlab: 'HT' = high blood pressure. 'Gestational DM' = pregnancy ke dauran hone wali diabetes. 'Febrile illness' = tez bukhar wali bimari. 'Drug ingestion' = pregnancy ke dauran li gayi koi dawai. Agar kuch applicable nahi to 'no' likho."
    },
    "family_history": {
        "en": "'Consanguineous marriage' means the child's parents are blood relatives (like first cousins) — this is asked because it's medically relevant for certain inherited eye conditions, and your answer stays completely confidential.",
        "hi": "'Consanguineous marriage' का मतलब है बच्चे के माता-पिता आपस में रक्त संबंधी हैं (जैसे चचेरे भाई-बहन) — यह इसलिए पूछा जाता है क्योंकि कुछ अनुवांशिक आँख की समस्याओं के लिए यह medically जरूरी है, और आपका जवाब पूरी तरह गोपनीय रहेगा।",
        "hinglish": "'Consanguineous marriage' matlab bachche ke parents aapas mein blood relation mein hain (jaise cousins) — yeh isliye poocha jaata hai kyunki kuch genetic eye problems ke liye yeh medically zaroori hai, aur aapka jawab puri tarah confidential rahega."
    },
}

_CLARIFY_HINTS = [
    "what is", "what does", "meaning", "means", "explain", "don't understand",
    "dont understand", "confused", "samjha", "samajh nahi", "samjhao", "matlab",
    "kya hota", "kya matlab", "kya hai", "क्या है", "क्या होता", "मतलब", "समझ नहीं",
]

# Broader than _CLARIFY_HINTS — catches genuine questions the parent might
# ask mid-intake that AREN'T about jargon meaning (e.g. "should I be
# worried?", "kal appointment mil sakti hai?"). Combined with a trailing "?"
# check, this decides whether to answer the question instead of trying to
# validate the message as an answer to the current step.
_QUESTION_HINTS = _CLARIFY_HINTS + [
    "why", "how", "should i", "should we", "is it", "will it", "can i", "can we",
    "kya", "kyun", "kyu", "kaise", "kab", "konsa", "kaunsa",
    "क्या", "क्यों", "कैसे", "कब", "कौनसा",
]

def is_clarification_request(text: str) -> bool:
    """True if the parent is asking what a question/term means, rather than
    answering it — e.g. 'what is diplopia?' or 'LSCS ka matlab?'."""
    t = (text or "").strip().lower()
    if not t:
        return False
    return any(h in t for h in _CLARIFY_HINTS)

def is_question(text: str) -> bool:
    """Broader check: does this look like the parent asking something,
    rather than attempting to answer the current step at all? Ends with '?'
    or contains a question word/phrase in en/hi/hinglish."""
    t = (text or "").strip().lower()
    if not t:
        return False
    if t.endswith("?"):
        return True
    return any(h in t for h in _QUESTION_HINTS)

def explain_field(field: str, lang: str) -> str | None:
    """Simple explanation for the jargon in a given step's question, if any."""
    entry = GLOSSARY.get(field)
    if not entry:
        return None
    return entry.get(lang, entry.get("en"))

QA_INTERRUPT_SYSTEM = {
    "en": f"""{CLINIC_CONTEXT}
You are mid-intake with a parent who just asked a genuine question instead of answering the current question. Answer their question warmly and briefly (2-4 sentences), in plain language. NEVER diagnose or predict medical severity — for anything clinical, gently note that Dr. Trupti Kadam will address it during the exam. Do not repeat or restate the original intake question — the system will show it again right after your answer.""",
    "hi": f"""{CLINIC_CONTEXT}
आप एक parent के साथ intake के बीच में हैं, जिन्होंने अभी जवाब देने की बजाय एक असली सवाल पूछा है। उनके सवाल का गर्मजोशी से और संक्षेप में (2-4 वाक्य) जवाब दें, सरल भाषा में। कभी diagnosis न दें या गंभीरता का अंदाज़ा न लगाएं — किसी भी clinical बात के लिए, धीरे से बताएं कि डॉ. तृप्ति कदम जांच के दौरान इसे देखेंगी। मूल intake सवाल न दोहराएं — सिस्टम आपके जवाब के तुरंत बाद उसे फिर से दिखाएगा।""",
    "hinglish": f"""{CLINIC_CONTEXT}
Aap ek parent ke saath intake ke beech mein ho, jinhone abhi jawab dene ki bajaye ek genuine sawaal poocha hai. Unke sawaal ka warmly aur briefly (2-4 sentences) jawab do, simple bhasha mein. Kabhi diagnose mat karo ya severity guess mat karo — kisi bhi clinical baat ke liye, dheere se batao ki Dr. Trupti Kadam exam ke dauran isse dekhengi. Original intake sawaal mat dohrao ya repeat mat karo — system aapke jawab ke turant baad usse dobara dikhayega."""
}

async def answer_question(context_question: str, parent_question: str, lang: str = "en") -> str:
    """Short, warm answer to a genuine question the parent asks mid-intake,
    for anything the fixed GLOSSARY doesn't already cover. Falls back to ''
    (the flow just re-shows the plain question) if Groq is unavailable."""
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return ""
    system = QA_INTERRUPT_SYSTEM.get(lang, QA_INTERRUPT_SYSTEM["en"])
    user_content = f"Current intake question: {context_question}\nParent asked instead: {parent_question.strip()[:300]}"
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.5,
        "max_completion_tokens": 300,
        "reasoning_effort": "low",  # gpt-oss defaults to 'medium' and can burn the whole token budget "thinking" before answering
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.post(GROQ_URL, json=payload, headers=headers)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return ""

# ── Human-touch acknowledgments ─────────────────────────────────────────────
# The FLOWS above stay 100% deterministic on purpose (backend owns question
# order/validation, not the LLM) — but a short, warm one-line reaction before
# each fixed question makes the conversation feel like a person is on the
# other end, not a form. This never changes the question itself, only what
# comes before it, and fails silently (empty string) if Groq is unavailable
# or slow, so the flow never breaks or stalls waiting on it.
HUMANIZE_SYSTEM = {
    "en": "You are a warm, friendly clinic receptionist chatting with a parent. They just answered a question. Write ONE short, natural, warm reaction (5-12 words) to what they said, like a caring human would say before moving on. No questions, no medical advice, no repeating their answer word-for-word — just a brief genuine acknowledgment.",
    "hi": "आप एक गर्मजोशी भरी, दोस्ताना क्लिनिक रिसेप्शनिस्ट हैं, माता-पिता से बात कर रही हैं। उन्होंने अभी एक सवाल का जवाब दिया है। उस पर एक छोटी, स्वाभाविक, गर्मजोशी भरी प्रतिक्रिया (5-12 शब्द) लिखें, जैसे एक caring इंसान आगे बढ़ने से पहले कहेगा। कोई सवाल नहीं, कोई medical advice नहीं, उनका जवाब शब्द-दर-शब्द न दोहराएं — बस एक संक्षिप्त सच्ची स्वीकृति।",
    "hinglish": "Aap ek warm, friendly clinic receptionist ho, parent se baat kar rahi ho. Unhone abhi ek sawaal ka jawab diya hai. Uspar ek chhota, natural, warm reaction (5-12 words) likho, jaise ek caring insaan aage badhne se pehle kahega. Koi sawaal nahi, koi medical advice nahi, unka jawab word-for-word mat dohrao — bas ek short genuine acknowledgment."
}

async def humanize_ack(user_answer: str, lang: str = "en") -> str:
    """Short warm reaction to the parent's last answer. Returns '' (and the
    flow just shows the plain next question) if Groq isn't configured, is
    slow, or errors — this is a nice-to-have, never a blocker."""
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return ""
    if not (user_answer or "").strip():
        return ""
    system = HUMANIZE_SYSTEM.get(lang, HUMANIZE_SYSTEM["en"])
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_answer.strip()[:200]},
        ],
        "temperature": 0.7,
        "max_completion_tokens": 200,
        "reasoning_effort": "low",
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:  # short timeout — must never stall the flow
            r = await client.post(GROQ_URL, json=payload, headers=headers)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return ""

HUMANIZE_VALIDATE_SYSTEM = {
    "en": f"""{CLINIC_CONTEXT}
You are checking a parent's reply during a clinic intake question, deciding what kind of reply it is, and responding appropriately.

You will get:
QUESTION: <the question that was asked>
PARENT'S REPLY: <what they typed>

Classify the reply as exactly ONE of:
- VALID: a genuine, on-topic attempt to answer the question (even if brief, like "no" or "3 months")
- QUESTION: the parent is asking something instead of answering — about the clinic, the condition, what to expect, timing, cost, etc.
- INVALID: gibberish, a random typo, or completely unrelated text that is neither a real answer nor a real question

Reply in EXACTLY this format, nothing else:
Line 1: the single word VALID, QUESTION, or INVALID
Line 2:
  - If VALID: ONE short warm human reaction (5-12 words), not repeating their answer word-for-word.
  - If QUESTION: a short, warm, helpful answer (2-4 sentences). Never diagnose or predict severity — for anything clinical, say Dr. Trupti Kadam will confirm during the exam.
  - If INVALID: ONE short, gentle nudge asking them to answer in their own words (do not repeat the full question).""",

    "hi": f"""{CLINIC_CONTEXT}
आप एक clinic intake सवाल के दौरान parent के जवाब की जांच कर रहे हैं, decide कर रहे हैं कि यह किस तरह का जवाब है, और उसी हिसाब से respond कर रहे हैं।

आपको मिलेगा:
QUESTION: <जो सवाल पूछा गया>
PARENT'S REPLY: <उन्होंने क्या लिखा>

जवाब को इनमें से बिल्कुल एक श्रेणी में रखें:
- VALID: सवाल का एक असली, relevant जवाब (भले ही छोटा हो, जैसे "no" या "3 महीने")
- QUESTION: parent जवाब देने के बजाय कुछ पूछ रहे हैं — क्लिनिक, बीमारी, आगे क्या होगा, समय, खर्च वगैरह के बारे में
- INVALID: बकवास, random typo, या पूरी तरह असंबंधित टेक्स्ट जो न जवाब है न सवाल

बिल्कुल इसी format में जवाब दें, कुछ और नहीं:
Line 1: सिर्फ अंग्रेज़ी शब्द VALID, QUESTION, या INVALID (हमेशा अंग्रेज़ी में ही लिखें)
Line 2:
  - अगर VALID है: एक छोटी गर्मजोशी भरी प्रतिक्रिया (5-12 शब्द), हिंदी में, उनका जवाब शब्द-दर-शब्द न दोहराएं।
  - अगर QUESTION है: एक छोटा, गर्मजोशी भरा, मददगार जवाब (2-4 वाक्य), हिंदी में। कभी diagnosis न दें या गंभीरता का अंदाज़ा न लगाएं — किसी भी clinical बात के लिए कहें कि डॉ. तृप्ति कदम जांच के दौरान पक्का बताएंगी।
  - अगर INVALID है: एक छोटा, नरम अनुरोध हिंदी में कि वे अपने शब्दों में जवाब दें (पूरा सवाल न दोहराएं)।""",

    "hinglish": f"""{CLINIC_CONTEXT}
Aap ek clinic intake sawaal ke dauran parent ke reply ki jaanch kar rahe ho, decide kar rahe ho ki yeh kis tarah ka reply hai, aur usi hisaab se respond kar rahe ho.

Aapko milega:
QUESTION: <jo sawaal poocha gaya>
PARENT'S REPLY: <unhone kya likha>

Reply ko in mein se bilkul ek category mein rakho:
- VALID: sawaal ka ek genuine, relevant jawab (chhota bhi ho to theek, jaise "no" ya "3 mahine")
- QUESTION: parent jawab dene ke bajaye kuch pooch rahe hain — clinic, bimari, aage kya hoga, time, cost waghera ke baare mein
- INVALID: bakwas, random typo, ya bilkul unrelated text jo na jawab hai na sawaal

Bilkul isi format mein reply karo, kuch aur nahi:
Line 1: sirf English word VALID, QUESTION, ya INVALID (hamesha English mein hi likho)
Line 2:
  - Agar VALID hai: ek chhota warm human reaction (5-12 words), Hinglish mein, unka jawab word-for-word mat dohrao.
  - Agar QUESTION hai: ek chhota, warm, helpful jawab (2-4 sentences), Hinglish mein. Kabhi diagnose mat karo ya severity guess mat karo — kisi bhi clinical baat ke liye kaho ki Dr. Trupti Kadam examination ke dauran pakka bataengi.
  - Agar INVALID hai: ek chhota, gentle nudge Hinglish mein ki wo apne shabdon mein jawab dein (poora sawaal mat dohrao)."""
}

async def humanize_and_validate(question: str, user_answer: str, lang: str = "en") -> tuple[str, str]:
    """Single Groq call that classifies the parent's reply as VALID (a real
    answer — catches gibberish/typos like 'koj' that pass length checks but
    aren't real answers), QUESTION (they asked something instead — gets an
    actual short helpful answer, not just a re-ask nudge), or INVALID
    (gibberish/unrelated). Returns (verdict, message). Fails OPEN as VALID
    with no acknowledgment if Groq is unavailable — never block a real
    parent's answer because the AI service hiccuped."""
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return "VALID", ""
    if not (user_answer or "").strip():
        return "VALID", ""

    system = HUMANIZE_VALIDATE_SYSTEM.get(lang, HUMANIZE_VALIDATE_SYSTEM["en"])
    user_content = f"QUESTION: {question}\nPARENT'S REPLY: {user_answer.strip()[:200]}"
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.3,
        "max_completion_tokens": 300,  # QUESTION replies need more room than a short ack
        "reasoning_effort": "low",
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:  # short timeout — must never stall the flow
            r = await client.post(GROQ_URL, json=payload, headers=headers)
            r.raise_for_status()
            raw = r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return "VALID", ""  # fail open — never block a real answer over a Groq hiccup

    lines = [l.strip() for l in raw.splitlines() if l.strip()]
    if not lines:
        return "VALID", ""
    first = lines[0].upper()
    message = lines[1] if len(lines) > 1 else ""
    # Ambiguous/unexpected model output also fails open as VALID — only a
    # clear, explicit QUESTION or INVALID on line 1 changes the outcome.
    if "QUESTION" in first:
        return "QUESTION", message
    if "INVALID" in first:
        return "INVALID", message
    return "VALID", message

EDUCATION_POINTS = {
    "en": [
        "Early detection of squint/lazy eye is crucial before age 7.",
        "Regular eye exams matter even if no obvious problem is seen.",
        "Screen time should be limited for children under 5.",
        "Red flags to watch: head tilting, eye rubbing, squinting to see."
    ],
    "hi": [
        "7 साल से पहले भेंगापन/lazy eye का इलाज जरूरी है।",
        "नियमित आँखों की जांच महत्वपूर्ण है, भले ही कोई समस्या न दिखे।",
        "5 साल से कम बच्चों में screen time कम रखें।",
        "Red flags: सिर टेढ़ा करना, आँखें रगड़ना, देखने के लिए आँखें सिकोड़ना।"
    ],
    "hinglish": [
        "7 saal se pehle squint/lazy eye ka treatment zaruri hai.",
        "Regular eye check-up important hai, chahe koi problem na dikhe.",
        "5 saal se kam baccho mein screen time kam rakho.",
        "Red flags: sir tedha karna, aankh ragadna, dekhne ke liye aankhein sikodna."
    ],
}

EDUCATION_INTRO = {
    "en": "Appointment confirmed! Before we finish, here's some helpful information about your child's eye health:",
    "hi": "Appointment confirm हो गई! खत्म करने से पहले, कुछ जरूरी जानकारी:",
    "hinglish": "Appointment confirm ho gaya! Khatam karne se pehle, kuch zaroori jaankari:"
}

EDUCATION_PROMPT_QUESTIONS = {
    "en": "Do you have any questions about eye care for your child? (Type your question, or 'no' if none)",
    "hi": "क्या आपके कोई सवाल हैं? (सवाल लिखें, या कोई सवाल नहीं तो 'no' लिखें)",
    "hinglish": "Koi sawaal hai? (sawaal likho, ya 'no' likho agar koi sawaal nahi)"
}

_END_TOKENS  = {"no","nope","nothing","none","nahi","नहीं","skip","done","thanks"}
_END_PHRASES = ["no questions", "thank you"]

def is_ending_reply(text: str) -> bool:
    t = (text or "").strip().lower()
    if t in _END_TOKENS or any(p in t for p in _END_PHRASES):
        return True
    tokens = tokenize(t)
    return bool(tokens & _END_TOKENS)

def education_closing(child_name: str, lang: str) -> str:
    name = child_name or "your child"
    return {
        "en": f"Thank you for visiting NeuroVista Eye Care. We look forward to caring for {name}. 🙏",
        "hi": f"धन्यवाद! NeuroVista Eye Care में आपका स्वागत है। हम {name} की देखभाल के लिए तैयार हैं। 🙏",
        "hinglish": f"Shukriya! NeuroVista Eye Care mein aapka swagat hai. Hum {name} ki dekhbhaal ke liye ready hain. 🙏",
    }.get(lang, f"Thank you for visiting NeuroVista Eye Care. We look forward to caring for {name}. 🙏")

MODULE6_FALLBACK = {
    "en": "That's a great question — Dr. Trupti Kadam will discuss this with you in detail during the examination. Do you have any other questions? (or type 'no' to finish)",
    "hi": "यह अच्छा सवाल है — डॉ. तृप्ति कदम जांच के दौरान इस पर विस्तार से बात करेंगी। कोई और सवाल है? (या खत्म करने के लिए 'no' लिखें)",
    "hinglish": "Yeh accha sawaal hai — Dr. Trupti Kadam examination ke dauran isse detail mein discuss karengi. Koi aur sawaal hai? (ya 'no' likho finish karne ke liye)"
}

async def ask_groq(messages: List[Dict], language: str = "en", module: int = 1) -> str:
    fallback = MODULE6_FALLBACK if module == 6 else FALLBACKS
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return fallback.get(language, fallback["en"])

    agent = AGENTS.get(module, AGENTS[1])
    system = agent.get(language, agent["en"])

    # Module 6 is free-form reassurance chat — keep it human and short, not
    # an essay. A hard token cap backs up the prompt instructions in case
    # the model tries to write a long answer anyway.
    max_tokens = 350 if module == 6 else 700

    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system}, *messages],
        "temperature": 0.4,
        "max_completion_tokens": max_tokens,
        "reasoning_effort": "low",  # gpt-oss defaults to 'medium' and can burn the whole token budget "thinking" before answering
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=25) as client:
            r = await client.post(GROQ_URL, json=payload, headers=headers)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        print(f"❌ Groq {e.response.status_code}: {e.response.text[:200]}")
        return fallback.get(language, fallback["en"])
    except Exception as e:
        print(f"❌ Groq error: {e}")
        return fallback.get(language, fallback["en"])