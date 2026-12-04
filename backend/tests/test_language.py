import pytest

from app.agent.language import detect


@pytest.mark.parametrize("text,lang", [
    # What Gemini's live transcript actually produced in the bench runs.
    ("ऑर्डर 4521 ते 40 कार्टन पुण्याला पाठवा", "Marathi"),
    ("Sacreta स्टॉक किती आहे?", "Marathi"),
    ("पाटील किराणा कडून दहा हजार रुपये रोख मिळाले।", "Marathi"),
    ("तूर डाळ वीस बॅग आली, श्री ट्रेडर्स कडून, तीन हजार रुपये दराने.", "Marathi"),
    ("थांबा थांबा, पुरे झालं", "Marathi"),
    ("हो", "Marathi"),
    ("ऑर्डर 4521 के 40 कार्टन पुणे भेज दो।", "Hindi"),
    ("चावल का स्टॉक कितना बचा है?", "Hindi"),
    ("Sharma Traders से ₹5,000 कैश पेमेंट आया है।", "Hindi"),
    ("हाँ, हो गया", "Hindi"),
    ("Order 4521 ke 40 cartons Pune dispatch karo.", "Hinglish"),
    ("Haan, kar do.", "Hinglish"),
    ("Dispatch forty cartons of order 4521 to Pune.", "English"),
    ("Stop, stop. That's enough.", "English"),
    ("How much sugar do we have?", "English"),
    ("ok", None),
    ("4521", None),
    ("", None),
])
def test_detect(text, lang):
    assert detect(text) == lang
