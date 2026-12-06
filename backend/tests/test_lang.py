import pytest

from app.lang import detect


@pytest.mark.parametrize(
    "text,expected",
    [
        ("यह E-47 फिर आ गया, क्या करूँ?", "hi"),
        ("नमस्ते, कंप्रेसर में E47 फॉल्ट आ रहा है। इसका क्या मतलब हो सकता है?", "hi"),
        ("CV-L3 चा belt एका बाजूला सरकतोय, काय करू?", "mr"),
        ("हा alarm पुन्हा आला आहे, आता काय करायचं?", "mr"),
        ("CNC-3-ல SP-21 alarm வருது, என்ன பண்ணணும்?", "ta"),
        ("வணக்கம், இயந்திரத்தில் அலாரம் வருகிறது.", "ta"),
        ("C2 pe E-47 phir aa gaya, kya karun?", "hinglish"),
        ("The compressor is showing E-47 again, what should I check?", "en"),
        ("E-47", None),
        ("OK", None),
        ("Nahi, quantity ek rakho.", "hinglish"),
        ("Haan, pakka karo.", "hinglish"),
        ("Bearing stock mein hai kya?", "hinglish"),
        ("Yes, go ahead and create it.", "en"),
        ("...", None),
        ("", None),
    ],
)
def test_detect(text, expected):
    assert detect(text) == expected
