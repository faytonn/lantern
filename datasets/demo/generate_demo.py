"""Generate Lantern's synthetic demonstration dataset.

THIS IS SYNTHETIC DATA. Every answer is assembled from hand-written phrase banks below. Nothing comes from real
students, real research participants or real language models; "source" and "model" values are simulated and
the model names (demo-llm-alpha, demo-llm-beta) are fictional.

Each answer is built from a claim of one of four kinds:
  correct     - a true explanation
  incorrect   - a common misconception
  ambiguous   - vague or only partly right
  irrelevant  - off-topic or non-answers
The kind is stored as metadata `_synthetic_truth` so experiments (scripts/simulate_annotation.py) can measure
prediction quality. The Lantern UI hides metadata keys that start with an underscore.

Usage:
    python generate_demo.py                      # ~5,100 answers -> lantern_demo.json
    python generate_demo.py --scale 1.6 -o big.json    # ~8,800 answers, the size of the original Lantern study
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

KINDS = ("correct", "incorrect", "ambiguous", "irrelevant")
KIND_WEIGHTS = (0.46, 0.30, 0.14, 0.10)

# --------------------------------------------------------------------------------------------- phrase banks
# Each claim is a list of paraphrases. Answers combine 1-2 claims of the same kind with openers and closers.

QUESTIONS_EN = {
    "climate": {
        "text": "What causes climate change?",
        "reference_answer": "Mainly human greenhouse gas emissions (CO2 from burning fossil fuels, methane, deforestation) "
        "that trap extra heat in the atmosphere.",
        "claims": {
            "correct": [
                ["burning fossil fuels releases carbon dioxide", "coal, oil and gas release CO2 when burned",
                 "emissions from burning fossil fuels", "power plants and cars burn fossil fuels and emit CO2"],
                ["greenhouse gases trap heat in the atmosphere", "CO2 and methane trap heat that would escape to space",
                 "extra greenhouse gases keep more heat near the surface", "the greenhouse effect gets stronger as gases build up"],
                ["deforestation means fewer trees absorb carbon", "cutting down forests releases stored carbon",
                 "clearing rainforests removes a carbon sink"],
                ["methane from livestock and agriculture", "cows and rice fields produce methane",
                 "agriculture emits methane and nitrous oxide"],
                ["rising atmospheric CO2 since the industrial revolution", "CO2 levels went from about 280 ppm to over 420 ppm",
                 "humans have increased carbon dioxide concentration a lot"],
            ],
            "incorrect": [
                ["the hole in the ozone layer lets in more heat", "ozone depletion is what warms the planet",
                 "the ozone hole causes global warming"],
                ["the sun is getting much hotter", "increased solar activity is the main cause",
                 "the sun's output has gone up a lot recently"],
                ["volcanoes emit more CO2 than humans", "volcanic eruptions are the biggest source of carbon dioxide"],
                ["it is just a natural cycle and humans have no effect", "the climate always changes naturally, people are not involved"],
                ["nuclear power plants heat up the air", "the heat from nuclear reactors warms the earth"],
            ],
            "ambiguous": [
                ["pollution", "pollution in general", "dirty air"],
                ["humans I guess", "people doing stuff", "human activity probably"],
                ["the weather is changing", "different weather patterns", "it gets hotter"],
                ["chemicals in the air", "gases"],
            ],
        },
    },
    "photosynthesis": {
        "text": "What happens during photosynthesis?",
        "reference_answer": "Plants use light energy, captured by chlorophyll, to turn carbon dioxide and water into glucose, releasing oxygen.",
        "claims": {
            "correct": [
                ["plants turn carbon dioxide and water into glucose", "CO2 and water are converted into sugar",
                 "the plant makes glucose from CO2 and H2O"],
                ["light energy is captured by chlorophyll", "chlorophyll absorbs sunlight", "the chloroplasts capture energy from light"],
                ["oxygen is released as a by-product", "the plant gives off oxygen", "O2 is produced and released into the air"],
                ["light energy is stored as chemical energy in sugar", "the energy of sunlight ends up stored in glucose"],
                ["the light reactions split water and the Calvin cycle fixes carbon", "water is split in the light-dependent reactions and carbon is fixed in the Calvin cycle"],
            ],
            "incorrect": [
                ["plants take in oxygen and release carbon dioxide", "plants breathe in oxygen and breathe out CO2 during photosynthesis"],
                ["plants get their food from the soil", "the plant eats nutrients from the soil to grow"],
                ["the sun gives the plant water", "sunlight turns into water inside the leaf"],
                ["photosynthesis only happens at night", "plants do it in the dark"],
            ],
            "ambiguous": [
                ["plants make food", "the plant makes energy", "plants grow"],
                ["something with the sun", "it uses light somehow"],
                ["leaves turn green", "the leaves do it"],
            ],
        },
    },
    "vaccines": {
        "text": "How do vaccines protect the body against disease?",
        "reference_answer": "They expose the immune system to a harmless form or part of a pathogen so it makes antibodies and memory cells, "
        "giving a faster response to a real infection.",
        "claims": {
            "correct": [
                ["they train the immune system to recognise a pathogen", "the immune system learns to recognise the virus",
                 "vaccines teach the body what the germ looks like"],
                ["the body produces antibodies", "B cells make antibodies against the antigen", "antibodies are made without getting sick"],
                ["memory cells allow a faster response later", "memory B and T cells remember the pathogen",
                 "the next real infection is fought off much faster"],
                ["they contain a weakened, inactivated or partial pathogen", "a harmless piece of the virus or a weakened version is injected",
                 "mRNA vaccines give instructions to make a harmless spike protein"],
                ["high vaccination rates give herd immunity", "when most people are immune the disease cannot spread easily"],
            ],
            "incorrect": [
                ["vaccines kill the virus directly", "the vaccine attacks and destroys the bacteria in your blood"],
                ["vaccines work like antibiotics", "it is basically a medicine that cures the infection"],
                ["they make you sick so you become stronger", "you get the full disease and survive it"],
                ["they change your DNA", "the vaccine rewrites your genes"],
            ],
            "ambiguous": [
                ["they make you immune", "you become protected", "they help the body"],
                ["something with the blood", "it boosts your health"],
                ["doctors give them to children", "you get a shot"],
            ],
        },
    },
    "inflation": {
        "text": "Why does inflation happen?",
        "reference_answer": "Prices rise in general when demand outgrows supply, when costs rise, or when the money supply grows faster than output.",
        "claims": {
            "correct": [
                ["the money supply grows faster than output", "too much money chasing too few goods",
                 "central banks create money faster than the economy grows"],
                ["demand grows faster than supply", "high demand pulls prices up", "demand-pull inflation when people spend more than can be produced"],
                ["production costs rise and firms pass them on", "higher energy and wage costs push prices up", "cost-push inflation from expensive inputs"],
                ["expectations of future inflation become self-fulfilling", "if people expect prices to rise they ask for higher wages and prices rise"],
                ["supply shocks reduce how much can be produced", "disruptions in supply chains make goods scarcer and pricier"],
            ],
            "incorrect": [
                ["shops are greedy and raise prices for no reason", "companies just decide to charge more"],
                ["inflation happens because the population grows", "more people means inflation"],
                ["taxes going down causes prices to rise", "lower taxes are the main reason for inflation"],
                ["it is caused by the stock market going up", "rising share prices create inflation"],
            ],
            "ambiguous": [
                ["the economy", "economic reasons", "because of the government"],
                ["prices go up", "everything gets more expensive"],
                ["money loses value", "the money is worth less"],
            ],
        },
    },
    "tcp": {
        "text": "What is the difference between TCP and UDP?",
        "reference_answer": "TCP is connection-oriented and reliable (ordering, retransmission, flow control); UDP is connectionless, "
        "has no delivery guarantees and lower overhead.",
        "claims": {
            "correct": [
                ["TCP is connection-oriented and UDP is connectionless", "TCP sets up a connection with a handshake, UDP just sends datagrams",
                 "TCP uses a three-way handshake while UDP does not"],
                ["TCP guarantees delivery and order, UDP does not", "TCP retransmits lost packets and keeps them in order",
                 "UDP gives no guarantee that packets arrive or arrive in order"],
                ["UDP has less overhead and lower latency", "UDP is faster because it has a smaller header and no acknowledgements",
                 "UDP is used for streaming, games and DNS where speed matters"],
                ["TCP has flow control and congestion control", "TCP slows down when the network is congested"],
            ],
            "incorrect": [
                ["UDP is more secure than TCP", "TCP is not encrypted but UDP is"],
                ["TCP is for wireless and UDP is for cables", "UDP only works on local networks"],
                ["UDP guarantees delivery but TCP does not", "TCP is the unreliable one"],
                ["they are the same thing with different names", "there is no real difference"],
            ],
            "ambiguous": [
                ["one is faster", "different speeds"],
                ["they are network protocols", "both are used on the internet"],
                ["TCP is better", "it depends"],
            ],
        },
    },
    "seasons": {
        "text": "Why does Earth have seasons?",
        "reference_answer": "Earth's axis is tilted about 23.5 degrees, so each hemisphere receives more direct sunlight and longer days "
        "for part of the orbit.",
        "claims": {
            "correct": [
                ["the Earth's axis is tilted", "the axial tilt of about 23.5 degrees", "Earth is tilted relative to its orbit"],
                ["sunlight hits more directly in summer", "the sun is higher in the sky so the light is more concentrated",
                 "rays arrive at a steeper angle and heat more"],
                ["days are longer in summer", "longer daylight hours in summer heat the hemisphere more"],
                ["the hemisphere tilted towards the sun has summer", "when the north is tilted toward the sun it is summer there and winter in the south"],
            ],
            "incorrect": [
                ["Earth is closer to the sun in summer", "the distance to the sun changes and that makes seasons",
                 "we are farther from the sun in winter"],
                ["the sun gets hotter and colder during the year", "the sun changes its temperature"],
                ["the moon blocks the sun in winter", "the moon causes the seasons"],
            ],
            "ambiguous": [
                ["because of the sun", "the sun", "it is about the sun"],
                ["the Earth moves", "the orbit"],
                ["the weather changes", "temperatures change"],
            ],
        },
    },
}

IRRELEVANT = [
    "I don't know", "no idea", "idk", "can I skip this one", "I like pizza", "asdf", "this question is boring",
    "my cat is sleeping on the keyboard", "what time is the exam", "I forgot", "pass", "lol",
    "the football match yesterday was great", "can you repeat the question", "I need coffee",
    "why do we have to answer this", "test test", "my favourite colour is blue", "nothing", "?",
]

OPENERS_HUMAN = ["", "", "", "I think ", "i think ", "basically ", "Mainly ", "because ", "it's because ", "probably ",
                 "As far as I know ", "well ", "so ", "I believe "]
OPENERS_LLM = ["", "The main cause is that ", "In short, ", "Essentially, ", "The primary reason is that ",
               "Fundamentally, ", "Scientifically speaking, ", "A concise answer: "]
JOINERS = [" and ", ", also ", " and also ", ". Also ", "; additionally, ", " plus "]
CLOSERS_HUMAN = ["", "", "", ".", ".", "!", " I think", " right?", " if I remember correctly", " lol"]
CLOSERS_LLM = [".", ".", ". This is the scientific consensus.", ". This explains the observed effect.", "."]

# ------------------------------------------------------------------------------------------- translations
# Smaller translated question sets (TRANSLATION relations) and one INSPIRED question.

TRANSLATED = {
    "climate-cs": {
        "of": "climate", "language": "cs", "relation": "TRANSLATION", "count": 320,
        "text": "Co způsobuje změnu klimatu?",
        "claims": {
            "correct": [["spalování fosilních paliv uvolňuje oxid uhličitý", "uhlí, ropa a plyn při spalování vypouštějí CO2"],
                        ["skleníkové plyny zadržují teplo v atmosféře", "CO2 a metan zachycují teplo"],
                        ["odlesňování snižuje pohlcování uhlíku", "kácení lesů uvolňuje uložený uhlík"]],
            "incorrect": [["ozonová díra pouští dovnitř více tepla", "za oteplování může ozonová díra"],
                          ["slunce je čím dál teplejší", "hlavní příčinou je silnější slunce"],
                          ["sopky vypouštějí více CO2 než lidé"]],
            "ambiguous": [["znečištění", "špinavý vzduch"], ["lidé asi", "lidská činnost možná"]],
        },
        "irrelevant": ["nevím", "netuším", "mám rád pizzu", "přeskočit", "kolik je hodin"],
        "openers": ["", "", "myslím, že ", "hlavně ", "protože "],
        "joiners": [" a ", ", taky ", " a také "],
    },
    "climate-de": {
        "of": "climate", "language": "de", "relation": "TRANSLATION", "count": 300,
        "text": "Was verursacht den Klimawandel?",
        "claims": {
            "correct": [["die Verbrennung fossiler Brennstoffe setzt Kohlendioxid frei", "Kohle, Öl und Gas setzen beim Verbrennen CO2 frei"],
                        ["Treibhausgase halten Wärme in der Atmosphäre zurück", "CO2 und Methan speichern Wärme"],
                        ["Abholzung bedeutet, dass weniger Bäume Kohlenstoff aufnehmen", "die Rodung von Wäldern setzt Kohlenstoff frei"]],
            "incorrect": [["das Ozonloch lässt mehr Wärme herein", "das Ozonloch verursacht die Erderwärmung"],
                          ["die Sonne wird immer heißer", "die Sonnenaktivität ist die Hauptursache"],
                          ["Vulkane stoßen mehr CO2 aus als Menschen"]],
            "ambiguous": [["Verschmutzung", "schmutzige Luft"], ["die Menschen wahrscheinlich", "irgendwie der Mensch"]],
        },
        "irrelevant": ["keine Ahnung", "weiß ich nicht", "ich mag Pizza", "überspringen"],
        "openers": ["", "", "ich glaube ", "hauptsächlich ", "weil "],
        "joiners": [" und ", ", außerdem ", " und auch "],
    },
    "seasons-es": {
        "of": "seasons", "language": "es", "relation": "TRANSLATION", "count": 260,
        "text": "¿Por qué la Tierra tiene estaciones?",
        "claims": {
            "correct": [["el eje de la Tierra está inclinado", "la inclinación del eje de unos 23,5 grados"],
                        ["en verano la luz del sol llega más directa", "los rayos llegan con un ángulo más alto y calientan más"],
                        ["los días son más largos en verano", "hay más horas de luz en verano"]],
            "incorrect": [["la Tierra está más cerca del sol en verano", "la distancia al sol cambia y eso causa las estaciones"],
                          ["el sol se calienta y se enfría durante el año"]],
            "ambiguous": [["por el sol", "el sol"], ["la Tierra se mueve", "la órbita"]],
        },
        "irrelevant": ["no sé", "ni idea", "me gusta la pizza", "paso"],
        "openers": ["", "", "creo que ", "porque ", "principalmente "],
        "joiners": [" y ", ", además ", " y también "],
    },
    "greenhouse": {
        "of": "climate", "language": "en", "relation": "INSPIRED", "count": 180,
        "text": "How does the greenhouse effect work?",
        "claims": {
            "correct": [["sunlight warms the surface, which emits infrared radiation", "the ground absorbs sunlight and radiates heat as infrared"],
                        ["greenhouse gases absorb infrared and re-emit it back down", "CO2 and water vapour absorb outgoing infrared radiation"],
                        ["without it Earth would be about 33 degrees colder", "the natural greenhouse effect keeps the planet habitable"]],
            "incorrect": [["the atmosphere is like a glass roof that stops wind", "gases form a solid layer that traps air"],
                          ["the ozone layer reflects heat back to earth"]],
            "ambiguous": [["gases trap stuff", "it keeps things warm"], ["it is like a greenhouse", "like in a glass house"]],
        },
        "irrelevant": IRRELEVANT[:8],
        "openers": OPENERS_HUMAN,
        "joiners": JOINERS,
    },
}

TYPOS = {"the": "teh", "because": "becuase", "receive": "recieve", "their": "there", "atmosphere": "atmosphre",
         "carbon": "carbn", "environment": "enviroment", "definitely": "definately", "which": "wich"}


def _humanise(text: str, rng: random.Random) -> str:
    if rng.random() < 0.45:
        text = text.lower()
    if rng.random() < 0.25:
        words = text.split()
        text = " ".join(TYPOS.get(w, w) if rng.random() < 0.5 else w for w in words)
    if rng.random() < 0.15:
        text = text.replace(",", "")
    return text


def _capitalise(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _compose(claims: dict, kind: str, rng: random.Random, style: str, openers, joiners, irrelevant, language: str = "en") -> str:
    if kind == "irrelevant":
        text = rng.choice(irrelevant)
        return _humanise(text, rng) if style == "human" else text
    groups = claims[kind]
    first = rng.choice(groups)
    parts = [rng.choice(first)]
    if rng.random() < (0.45 if style == "llm" else 0.25) and len(groups) > 1:
        second = rng.choice([g for g in groups if g is not first])
        parts.append(rng.choice(second))
    if style == "llm":
        opener = rng.choice(OPENERS_LLM)
        body = parts[0] + "".join(rng.choice(JOINERS[:3]) + p for p in parts[1:])
        return _capitalise(opener + body) + rng.choice(CLOSERS_LLM)
    opener = rng.choice(openers)
    body = parts[0] + "".join(rng.choice(joiners) + p for p in parts[1:])
    closers = CLOSERS_HUMAN if language == "en" else ["", "", ".", "!"]
    return _humanise(_capitalise(opener + body) + rng.choice(closers), rng)


def _answers(prefix: str, claims: dict, count: int, language: str, rng: random.Random, openers, joiners, irrelevant) -> list[dict]:
    answers = []
    for i in range(count):
        kind = rng.choices(KINDS, weights=KIND_WEIGHTS)[0]
        is_llm = rng.random() < 0.38 and language == "en"
        style = "llm" if is_llm else "human"
        if is_llm and kind == "irrelevant":
            kind = "ambiguous"  # the simulated models never answer off-topic
        if kind != "irrelevant" and not claims.get(kind):
            kind = "correct"
        answer = {
            "id": f"{prefix}-a{i + 1:04d}",
            "text": _compose(claims, kind, rng, style, openers, joiners, irrelevant, language),
            "language": language,
            "source": "llm" if is_llm else "human",
            "_synthetic_truth": kind,
        }
        if is_llm:
            answer["model"] = rng.choice(["demo-llm-alpha", "demo-llm-beta"])
        answers.append(answer)
    return answers


def generate(scale: float = 1.0, seed: int = 2024) -> dict:
    rng = random.Random(seed)
    questions = []
    base_counts = {"climate": 900, "photosynthesis": 760, "vaccines": 760, "inflation": 700, "tcp": 640, "seasons": 680}
    for key, spec in QUESTIONS_EN.items():
        questions.append(
            {
                "id": f"q-{key}",
                "text": spec["text"],
                "language": "en",
                "reference_answer": spec["reference_answer"],
                "answers": _answers(f"q-{key}", spec["claims"], int(base_counts[key] * scale), "en", rng, OPENERS_HUMAN, JOINERS, IRRELEVANT),
            }
        )
    relations = []
    for key, spec in TRANSLATED.items():
        questions.append(
            {
                "id": f"q-{key}",
                "text": spec["text"],
                "language": spec["language"],
                "answers": _answers(
                    f"q-{key}", spec["claims"], int(spec["count"] * scale), spec["language"], rng, spec["openers"], spec["joiners"], spec["irrelevant"]
                ),
            }
        )
        relations.append({"source": f"q-{spec['of']}", "target": f"q-{key}", "type": spec["relation"]})
    total = sum(len(q["answers"]) for q in questions)
    return {
        "dataset": "Lantern synthetic demonstration dataset",
        "synthetic": True,
        "notice": "Synthetic data generated from templates by datasets/demo/generate_demo.py. Not real research data; "
        "model names are fictional. Metadata _synthetic_truth holds the template category for experiments.",
        "generator": {"seed": seed, "scale": scale, "answers": total},
        "questions": questions,
        "relations": relations,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scale", type=float, default=1.0, help="multiply answer counts (1.6 gives ~8,800 answers)")
    parser.add_argument("--seed", type=int, default=2024)
    parser.add_argument("-o", "--output", default=str(Path(__file__).with_name("lantern_demo.json")))
    args = parser.parse_args()
    data = generate(args.scale, args.seed)
    Path(args.output).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {data['generator']['answers']} answers in {len(data['questions'])} questions to {args.output}")


if __name__ == "__main__":
    main()
