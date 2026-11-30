"""A HIRED hat ügynöke. Mindegyik egy rendszerprompt + egy függvény.

Egyszer futnak:   scout (állásfelderítő) → analyzer (hirdetéselemző) → matcher (illesztő)
Hurokban futnak:  writer (író) → fact_checker (tényellenőr) → critic (HR-kritikus)
A végén:          proofreader (nyelvi ellenőr: helyesírás, nyelvtan, fordítás; üres címek ki)

Külön, önéletrajz nélküli felhasználóknak: cv_interviewer (önéletrajz-interjú, chatbot).
"""
