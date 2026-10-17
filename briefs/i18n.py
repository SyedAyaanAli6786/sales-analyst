"""Static i18n for the pre-visit brief. Headings and sentence templates only.
Translations are a first draft and need native-speaker review before field use."""
LANGS = {"en": "English", "hi": "Hindi", "mr": "Marathi", "pt": "Portuguese"}
REVIEW_NOTE = "Translations are a first draft and need native-speaker review. Numbers come from the same governed layer in every language."

T = {
    "en": {
        "title": "Visit brief", "bought": "Bought this season vs last year", "packs": "packs", "overdue": "Overdue (as of {snap})",
        "disputed": "Disputed", "credits": "Pending credits", "credits_line": "{n} credits pending, {n30} older than the 30-day policy, oldest {oldest} days, value {val}",
        "no_credits": "No pending credits", "dealers": "Dealers that stopped scanning", "none": "None", "gap": "Stock signal", "last_order": "Last order",
        "stopped": "Has not ordered for {days} days; it ordered in the same window last year", "ov_line": "Overdue {total}, of which 90+ days {b90}",
        "no_overdue": "Nothing overdue", "disputed_yes": "Overdue is flagged as disputed: {val}", "disputed_no": "Nothing flagged as disputed",
        "gap_hi": "Sell-in is {si} while dealer scans are {sc}. Stock may be building at this distributor. This is a screening signal, not a prediction.",
        "gap_ok": "No stock-build signal: sell-in and dealer scans are moving together.", "gap_na": "Not enough scan data to read a signal.",
        "msg_head": "{name} ({id}) visit brief", "stale": "Data note", "unavailable": "Not available for your role",
    },
    "hi": {
        "title": "दौरे का सार", "bought": "इस सीज़न की खरीद बनाम पिछला साल", "packs": "पैक", "overdue": "बकाया ({snap} तक)",
        "disputed": "विवादित", "credits": "लंबित क्रेडिट", "credits_line": "{n} क्रेडिट लंबित, {n30} 30 दिन की नीति से पुराने, सबसे पुराना {oldest} दिन, मूल्य {val}",
        "no_credits": "कोई क्रेडिट लंबित नहीं", "dealers": "स्कैन बंद करने वाले डीलर", "none": "कोई नहीं", "gap": "स्टॉक संकेत", "last_order": "आखिरी ऑर्डर",
        "stopped": "{days} दिन से ऑर्डर नहीं दिया; पिछले साल इसी अवधि में ऑर्डर दिया था", "ov_line": "बकाया {total}, जिसमें 90+ दिन {b90}",
        "no_overdue": "कुछ भी बकाया नहीं", "disputed_yes": "बकाया विवादित चिह्नित है: {val}", "disputed_no": "कुछ भी विवादित नहीं",
        "gap_hi": "सेल-इन {si} है जबकि डीलर स्कैन {sc} हैं। इस वितरक के पास स्टॉक जमा हो सकता है। यह जाँच का संकेत है, भविष्यवाणी नहीं।",
        "gap_ok": "स्टॉक जमा होने का संकेत नहीं: सेल-इन और डीलर स्कैन साथ चल रहे हैं।", "gap_na": "संकेत पढ़ने के लिए स्कैन डेटा पर्याप्त नहीं।",
        "msg_head": "{name} ({id}) दौरे का सार", "stale": "डेटा नोट", "unavailable": "आपकी भूमिका के लिए उपलब्ध नहीं",
    },
    "mr": {
        "title": "भेटीचा सारांश", "bought": "या हंगामातील खरेदी विरुद्ध मागील वर्ष", "packs": "पॅक", "overdue": "थकबाकी ({snap} पर्यंत)",
        "disputed": "वादग्रस्त", "credits": "प्रलंबित क्रेडिट", "credits_line": "{n} क्रेडिट प्रलंबित, {n30} 30 दिवसांच्या धोरणापेक्षा जुनी, सर्वात जुनी {oldest} दिवस, मूल्य {val}",
        "no_credits": "कोणतेही क्रेडिट प्रलंबित नाही", "dealers": "स्कॅन थांबवलेले डीलर", "none": "कोणीही नाही", "gap": "स्टॉक संकेत", "last_order": "शेवटची ऑर्डर",
        "stopped": "{days} दिवसांपासून ऑर्डर नाही; गेल्या वर्षी याच कालावधीत ऑर्डर दिली होती", "ov_line": "थकबाकी {total}, त्यापैकी 90+ दिवस {b90}",
        "no_overdue": "काहीही थकलेले नाही", "disputed_yes": "थकबाकी वादग्रस्त म्हणून नोंदवली आहे: {val}", "disputed_no": "काहीही वादग्रस्त नाही",
        "gap_hi": "सेल-इन {si} आहे तर डीलर स्कॅन {sc} आहेत. या वितरकाकडे स्टॉक साचत असू शकतो. हा तपासणीचा संकेत आहे, अंदाज नाही.",
        "gap_ok": "स्टॉक साचण्याचा संकेत नाही: सेल-इन आणि डीलर स्कॅन सोबत चालत आहेत.", "gap_na": "संकेत वाचण्यासाठी स्कॅन डेटा पुरेसा नाही.",
        "msg_head": "{name} ({id}) भेटीचा सारांश", "stale": "डेटा सूचना", "unavailable": "तुमच्या भूमिकेसाठी उपलब्ध नाही",
    },
    "pt": {
        "title": "Resumo da visita", "bought": "Compras nesta safra vs ano anterior", "packs": "embalagens", "overdue": "Vencido (em {snap})",
        "disputed": "Contestado", "credits": "Créditos pendentes", "credits_line": "{n} créditos pendentes, {n30} acima da política de 30 dias, o mais antigo com {oldest} dias, valor {val}",
        "no_credits": "Nenhum crédito pendente", "dealers": "Revendas que pararam de escanear", "none": "Nenhuma", "gap": "Sinal de estoque", "last_order": "Último pedido",
        "stopped": "Sem pedidos há {days} dias; comprou na mesma janela no ano passado", "ov_line": "Vencido {total}, dos quais 90+ dias {b90}",
        "no_overdue": "Nada vencido", "disputed_yes": "Vencido marcado como contestado: {val}", "disputed_no": "Nada marcado como contestado",
        "gap_hi": "As vendas ao distribuidor estão {si} enquanto os scans das revendas estão {sc}. O estoque pode estar se acumulando. É um sinal de triagem, não uma previsão.",
        "gap_ok": "Sem sinal de acúmulo de estoque: vendas e scans andam juntos.", "gap_na": "Dados de scan insuficientes para ler um sinal.",
        "msg_head": "Resumo da visita: {name} ({id})", "stale": "Nota sobre os dados", "unavailable": "Não disponível para o seu perfil",
    },
}


def t(lang, key, **kw):
    s = T.get(lang, T["en"]).get(key) or T["en"][key]
    return s.format(**kw) if kw else s
