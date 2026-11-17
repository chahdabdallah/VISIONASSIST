"""Detector label vocabulary shared by search and spoken answers."""
import re
import unicodedata

FRENCH_LABELS = {
    "person": "personne", "bicycle": "vélo", "car": "voiture", "motorcycle": "moto",
    "bus": "bus", "truck": "camion", "traffic light": "feu de circulation",
    "stop sign": "panneau stop", "bench": "banc", "dog": "chien", "cat": "chat",
    "backpack": "sac à dos", "umbrella": "parapluie", "handbag": "sac à main",
    "bottle": "bouteille", "wine glass": "verre à vin", "cup": "tasse", "fork": "fourchette",
    "knife": "couteau", "spoon": "cuillère", "bowl": "bol", "chair": "chaise",
    "couch": "canapé", "potted plant": "plante en pot", "bed": "lit",
    "dining table": "table", "table": "table", "toilet": "toilettes", "tv": "télévision",
    "laptop": "ordinateur portable", "mouse": "souris", "keyboard": "clavier",
    "cell phone": "téléphone", "phone": "téléphone", "book": "livre", "clock": "horloge",
    "door": "porte", "doorway": "porte", "open door": "porte ouverte",
    "closed door": "porte fermée", "glass door": "porte vitrée", "stairs": "escalier",
    "staircase": "escalier", "elevator": "ascenseur", "escalator": "escalator",
    "ramp": "rampe", "handrail": "main courante", "exit sign": "panneau de sortie",
    "entrance sign": "panneau d'entrée", "crosswalk": "passage piéton",
    "curb": "bordure", "sidewalk": "trottoir", "wheelchair": "fauteuil roulant",
    "counter": "comptoir", "refrigerator": "réfrigérateur", "sink": "évier",
    "microwave": "micro-ondes", "oven": "four", "vase": "vase", "scissors": "ciseaux",
    "teddy bear": "ours en peluche", "remote": "télécommande", "suitcase": "valise",
    "banana": "banane", "apple": "pomme", "orange": "orange", "pizza": "pizza",
    "cake": "gâteau", "donut": "beignet", "sandwich": "sandwich",
    # Open-vocabulary detector (YOLOE) labels.
    "mug": "tasse", "painting": "tableau", "picture": "cadre", "poster": "affiche",
    "mirror": "miroir", "lamp": "lampe", "shelf": "étagère", "cabinet": "placard",
    "curtain": "rideau", "trash can": "poubelle", "fire extinguisher": "extincteur",
    "box": "boîte", "shoe": "chaussure", "glasses": "lunettes", "wallet": "portefeuille",
    "key": "clé", "pen": "stylo", "plate": "assiette", "jar": "bocal",
    "notebook": "cahier", "kettle": "bouilloire", "pot": "casserole", "pan": "poêle",
    "fan": "ventilateur", "headphones": "écouteurs", "watch": "montre", "hat": "chapeau",
    "light switch": "interrupteur", "power outlet": "prise électrique",
    "monitor": "écran", "water bottle": "bouteille d'eau", "stool": "tabouret",
    "pillow": "oreiller", "towel": "serviette", "flower": "fleur", "toy": "jouet",
    "horse": "cheval", "bird": "oiseau", "bowl": "bol", "toothbrush": "brosse à dents",
    "handbag": "sac à main", "tie": "cravate", "umbrella": "parapluie",
}

LABEL_WORDS = {
    "cup": ("cup", "mug", "tasse", "gobelet"), "bottle": ("bottle", "bouteille"),
    "person": ("person", "people", "someone", "somebody", "man", "woman", "personne", "quelqu'un"),
    "chair": ("chair", "seat", "chaise", "siege"), "door": ("door", "porte"),
    "dining table": ("table",), "table": ("table",), "cell phone": ("phone", "telephone"),
    "laptop": ("laptop", "computer", "ordinateur"), "car": ("car", "voiture"),
    "stairs": ("stairs", "staircase", "steps", "escalier"), "exit sign": ("exit", "sortie"),
    "dog": ("dog", "chien"), "book": ("book", "livre"), "bench": ("bench", "banc"),
    "mug": ("mug", "cup", "tasse"),
    "painting": ("painting", "picture", "portrait", "artwork", "tableau", "peinture"),
    "picture": ("picture", "frame", "photo", "cadre"), "poster": ("poster", "affiche"),
    "mirror": ("mirror", "miroir"), "glasses": ("glasses", "lunettes"),
    "key": ("key", "keys", "cle", "cles"), "wallet": ("wallet", "portefeuille"),
    "trash can": ("trash", "bin", "garbage", "poubelle"), "monitor": ("monitor", "screen", "ecran"),
}


_GENERIC = {"sign", "open", "closed", "glass", "light", "dining", "fermee", "ouverte", "vitree"}


def fold(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in text if not unicodedata.combining(c))


def label_words(label):
    """Spoken words (English and French) that name a detector label."""
    key = label.casefold()
    words = set(LABEL_WORDS.get(key, ()))
    words.update(re.findall(r"[a-z]+", key))
    french = FRENCH_LABELS.get(key)
    if french:
        words.update(re.findall(r"[a-z]+", fold(french)))
    # Adjectives and generic words do not name a thing on their own.
    return {w for w in words if len(w) > 2} - _GENERIC


def labels_named_in(text):
    """Detector labels a question refers to ("tasse" -> "cup")."""
    words = set(re.findall(r"[a-z]+", fold(text)))
    words |= {w[:-1] for w in words if w.endswith("s")}
    return {label for label in set(FRENCH_LABELS) | set(LABEL_WORDS)
            if label_words(label) & words}


# Furniture and fixtures the user's object usually rests on or stands near.
# For "what is this object?" they are background, not the answer.
BACKGROUND_LABELS = frozenset({
    "dining table", "table", "desk", "bed", "couch", "sofa",
    "refrigerator", "oven", "sink", "toilet", "tv", "monitor", "door", "window",
    "shelf", "cabinet", "wall", "floor", "potted plant",
})
