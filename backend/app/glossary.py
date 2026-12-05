"""Fixed screen words in Hindi and Marathi, used before Google Cloud Translation.

Machine translation gets short labels wrong without context ("Store" as the verb "to
store", "PIN" as "to pin"). These are the words people tap all day, so they are chosen by
hand, in the everyday warehouse register (English loan words where that's what's said on
the floor: स्टॉक, ऑर्डर, डिस्पैच). Longer sentences go to Google.
"""

_HI = {
    "Reorder": "दोबारा मँगाएँ", "From paper": "कागज़ से", "Camera": "कैमरा", "Camera on": "कैमरा चालू",
    "Stock register": "स्टॉक रजिस्टर", "Khata": "खाता", "Read the pages": "पन्ने पढ़ें", "Start again": "फिर से शुरू करें",
    "What to order": "क्या मँगाना है", "Purchase orders": "खरीद ऑर्डर", "Goods arrived": "माल आ गया",
    "Send to supplier": "सप्लायर को भेजें", "check this": "जाँचें",
    "Store": "दुकान", "Store code": "दुकान कोड", "Stores": "दुकानें", "PIN": "पिन", "Login ID": "लॉगिन आईडी",
    "Stock": "स्टॉक", "Floor": "फ़्लोर", "Desk": "डेस्क", "Team": "टीम", "Money": "पैसा", "Overview": "सारांश",
    "Insights": "जानकारी", "Policies": "नियम", "Talk": "बोलें", "My shipments": "मेरे शिपमेंट",
    "Shipments": "शिपमेंट", "Approve": "मंज़ूर करें", "Reject": "नामंज़ूर करें", "Undo": "वापस लें",
    "Owner": "मालिक", "Manager": "मैनेजर", "Floor worker": "फ़्लोर कर्मचारी", "Supervisor": "सुपरवाइज़र",
    "Accountant": "अकाउंटेंट", "Driver": "ड्राइवर", "Position": "पद", "Positions": "पद", "People": "लोग",
    "Live": "लाइव", "Offline": "ऑफ़लाइन", "Connecting": "जुड़ रहा है", "Reconnecting": "फिर से जुड़ रहा है",
    "Send": "भेजें", "Change": "बदलें", "Sign in": "साइन इन करें", "Sign out": "साइन आउट",
    "Dispatch": "डिस्पैच", "Order": "ऑर्डर", "Orders": "ऑर्डर", "Supplier": "सप्लायर", "Suppliers": "सप्लायर",
    "Add stock": "स्टॉक जोड़ें", "Cancel": "रद्द करें", "Confirm": "पक्का करें", "Save": "सेव करें",
    "Join": "जुड़ें", "Edit": "बदलें", "Back": "वापस", "Next": "आगे", "Print poster": "पोस्टर प्रिंट करें",
    "Remove access": "एक्सेस हटाएँ", "Let in": "अंदर लें", "Turn down": "मना करें",
    "Ask KaamAI": "KaamAI से पूछें", "Hands-free": "हैंड्स-फ़्री", "Hold to talk": "दबाकर बोलें",
    "Dispatch an order": "ऑर्डर डिस्पैच करें", "Stock aaya": "स्टॉक आया", "Payment mila": "पेमेंट मिला",
    "Or tap": "या टैप करें", "Conversation": "बातचीत", "What KaamAI did": "KaamAI ने क्या किया",
    "Tap the mic and speak": "माइक दबाएँ और बोलें", "List": "सूची", "Table": "टेबल",
    "Waiting for you": "आपका इंतज़ार", "On the floor now": "अभी फ़्लोर पर", "Stock to watch": "ध्यान देने वाला स्टॉक",
    "Latest shipments": "हाल के शिपमेंट", "Invite people": "लोगों को बुलाएँ", "Change PIN": "पिन बदलें",
    "Set floor PIN": "फ़्लोर पिन सेट करें", "New position": "नया पद", "Store details": "दुकान की जानकारी",
    "Save details": "जानकारी सेव करें", "Save limits": "सीमा सेव करें", "Limits": "सीमाएँ",
    "Name": "नाम", "City": "शहर", "Address": "पता", "Phone": "फ़ोन", "Email": "ईमेल", "Password": "पासवर्ड",
    "Continue with Google": "Google से जारी रखें", "or": "या", "Bolo, aur kaam ho jaye.": "बोलो, और काम हो जाए।",
    "Bolo, aur kaam ho jaye. Floor phone sign-in.": "बोलो, और काम हो जाए। फ़्लोर फ़ोन साइन-इन।",
    "Bolo, aur kaam ho jaye. Sign in to start your shift.": "बोलो, और काम हो जाए। शिफ़्ट शुरू करने के लिए साइन इन करें।",
}

_MR = {
    "Reorder": "पुन्हा मागवा", "From paper": "कागदावरून", "Camera": "कॅमेरा", "Camera on": "कॅमेरा चालू",
    "Stock register": "स्टॉक रजिस्टर", "Khata": "खाते", "Read the pages": "पाने वाचा", "Start again": "पुन्हा सुरू करा",
    "What to order": "काय मागवायचे", "Purchase orders": "खरेदी ऑर्डर", "Goods arrived": "माल आला",
    "Send to supplier": "पुरवठादाराला पाठवा", "check this": "तपासा",
    "Store": "दुकान", "Store code": "दुकान कोड", "Stores": "दुकाने", "PIN": "पिन", "Login ID": "लॉगिन आयडी",
    "Stock": "स्टॉक", "Floor": "फ्लोर", "Desk": "डेस्क", "Team": "टीम", "Money": "पैसे", "Overview": "आढावा",
    "Insights": "माहिती", "Policies": "नियम", "Talk": "बोला", "My shipments": "माझे शिपमेंट",
    "Shipments": "शिपमेंट", "Approve": "मंजूर करा", "Reject": "नामंजूर करा", "Undo": "मागे घ्या",
    "Owner": "मालक", "Manager": "मॅनेजर", "Floor worker": "फ्लोर कर्मचारी", "Supervisor": "सुपरवायझर",
    "Accountant": "अकाउंटंट", "Driver": "ड्रायव्हर", "Position": "पद", "Positions": "पदे", "People": "लोक",
    "Live": "लाइव्ह", "Offline": "ऑफलाइन", "Connecting": "जोडत आहे", "Reconnecting": "पुन्हा जोडत आहे",
    "Send": "पाठवा", "Change": "बदला", "Sign in": "साइन इन करा", "Sign out": "साइन आउट",
    "Dispatch": "डिस्पॅच", "Order": "ऑर्डर", "Orders": "ऑर्डर", "Supplier": "पुरवठादार", "Suppliers": "पुरवठादार",
    "Add stock": "स्टॉक जोडा", "Cancel": "रद्द करा", "Confirm": "पक्के करा", "Save": "सेव्ह करा",
    "Join": "सामील व्हा", "Edit": "बदला", "Back": "मागे", "Next": "पुढे", "Print poster": "पोस्टर प्रिंट करा",
    "Remove access": "प्रवेश काढा", "Let in": "आत घ्या", "Turn down": "नकार द्या",
    "Ask KaamAI": "KaamAI ला विचारा", "Hands-free": "हँड्स-फ्री", "Hold to talk": "दाबून बोला",
    "Dispatch an order": "ऑर्डर डिस्पॅच करा", "Stock aaya": "स्टॉक आला", "Payment mila": "पेमेंट मिळाले",
    "Or tap": "किंवा टॅप करा", "Conversation": "संभाषण", "What KaamAI did": "KaamAI ने काय केले",
    "Tap the mic and speak": "माइक दाबा आणि बोला", "List": "यादी", "Table": "टेबल",
    "Waiting for you": "तुमची वाट पाहत आहे", "On the floor now": "आत्ता फ्लोरवर", "Stock to watch": "लक्ष ठेवायचा स्टॉक",
    "Latest shipments": "अलीकडचे शिपमेंट", "Invite people": "लोकांना बोलवा", "Change PIN": "पिन बदला",
    "Set floor PIN": "फ्लोर पिन सेट करा", "New position": "नवीन पद", "Store details": "दुकानाची माहिती",
    "Save details": "माहिती सेव्ह करा", "Save limits": "मर्यादा सेव्ह करा", "Limits": "मर्यादा",
    "Name": "नाव", "City": "शहर", "Address": "पत्ता", "Phone": "फोन", "Email": "ईमेल", "Password": "पासवर्ड",
    "Continue with Google": "Google ने पुढे जा", "or": "किंवा", "Bolo, aur kaam ho jaye.": "बोला, आणि काम होऊ द्या.",
    "Bolo, aur kaam ho jaye. Floor phone sign-in.": "बोला, आणि काम होऊ द्या. फ्लोर फोन साइन-इन.",
    "Bolo, aur kaam ho jaye. Sign in to start your shift.": "बोला, आणि काम होऊ द्या. शिफ्ट सुरू करण्यासाठी साइन इन करा.",
}

GLOSSARY: dict[str, dict[str, str]] = {"hi": _HI, "mr": _MR}
