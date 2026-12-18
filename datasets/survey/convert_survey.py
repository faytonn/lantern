"""Convert the idiom/proverb survey exports into one Lantern import file.

The survey ran in four languages (cs, az, tr, en). Each respondent:
  * read three short stories and wrote the idiom/proverb they think each story shows (open answer),
  * wrote two short stories that express a given idiom/proverb (open answer).

Every open field becomes a Lantern question; every non-empty response becomes an answer.
Stories are read from the survey .docx files when given. The Czech survey document was not
available, so its question texts say so instead of inventing a story.

Usage (from the repo root):
    python datasets/survey/convert_survey.py --responses-dir ~/Downloads \
        --docx en="~/Downloads/SurveyEngV7 (3).docx" --docx az=... --docx tr=... \
        --out datasets/survey/idiom_survey.json

The output contains respondents' answers, so it is gitignored. Respondents are anonymous;
only the survey's own response id, age and language background are kept as answer metadata.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import zipfile
from pathlib import Path

LANGS = {
    # code: (response file suffix, display name, guess-text field pattern, knowledge, confidence, proficiency field)
    "cs": ("cz", "Czech", "story{n}_proverb_text", "story{n}_proverb_knowledge", "story{n}_proverb_confidence", "czech_proficiency"),
    "az": ("az", "Azerbaijani", "story{n}_q1b", "story{n}_q1a", "story{n}_q2", "az_level"),
    "tr": ("tr", "Turkish", "story{n}_idiom_text", "story{n}_idiom_knowledge", "story{n}_confidence", "turkish_proficiency"),
    "en": ("gb", "English", "story{n}_idiom", "story{n}_idiom_knowledge", "story{n}_confidence", "english_proficiency"),
}

GUESS_PROMPT = {
    "cs": "Které přísloví nebo rčení nejlépe vystihuje tento příběh?",
    "az": "Bu hekayəyə ən uyğun deyim və ya məsəl hansıdır?",
    "tr": "Bu hikâyeye en uygun deyim veya atasözü hangisi?",
    "en": "Which idiom or proverb best fits this story?",
}

# Part 3 prompts, copied from the survey documents. The Czech prompts are unknown.
WRITING = {
    "en": [
        ("story_grass_greener", "The grass is always greener on the other side"),
        ("story_jack_of_all_trades", "Jack of all trades, master of none"),
    ],
    "az": [
        ("story_writing_1", "Qonşunun toyuğu qonşuya qaz görünər"),
        ("story_writing_2", "Qarın qardaşdan irəlidir"),
    ],
    "tr": [
        ("story_writing_1", "Komşunun tavuğu komşuya kaz görünür"),
        ("story_writing_2", "Ayağını yorganına göre uzat"),
    ],
    "cs": [
        ("story_writing_1", None),
        ("story_writing_2", None),
    ],
}
WRITING_PROMPT = {
    "en": "Write a short story (2-5 sentences) that expresses, without naming it: {p}",
    "az": "“{p}” məsəlinin mənasını ifadə edən qısa bir hekayə yazın.",
    "tr": "Şu deyimi ifade eden kısa bir hikâye yazın: {p}",
}

STORY_MARK = r"(?:Story|Hikâye|Hekayə)\s*{n}\s*(.*?)\s*1a\."


def docx_text(path: Path) -> str:
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")
    paras = []
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        text = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", para, flags=re.S))
        if text.strip():
            paras.append(html.unescape(text).strip())
    return "\n".join(paras)


def stories_from_docx(path: Path) -> dict[int, str]:
    text = docx_text(path)
    out = {}
    for n in (1, 2, 3):
        m = re.search(STORY_MARK.format(n=n), text, flags=re.S)
        if m:
            out[n] = re.sub(r"\s+", " ", m.group(1)).strip()
    return out


def clean(value) -> str:
    return str(value or "").strip()


def respondent_meta(row: dict, lang: str) -> dict:
    d = row["data"]
    meta = {
        "respondent": row["id"],
        "response_status": row["status"],
        "age": clean(d.get("age")) or None,
        "native_language": clean(d.get("native_language")) or None,
        "proficiency": clean(d.get(LANGS[lang][5])) or None,
    }
    return {k: v for k, v in meta.items() if v is not None}


def convert(responses_dir: Path, docx: dict[str, Path]) -> dict:
    questions, relations = [], []
    for lang, (suffix, name, text_f, know_f, conf_f, _prof) in LANGS.items():
        rows = json.loads((responses_dir / f"responses-{suffix}-2.json").read_text(encoding="utf-8"))
        # Disqualified respondents failed the native-speaker screen and never saw the tasks.
        rows = [r for r in rows if r.get("status") != "DISQUALIFIED"]
        stories = stories_from_docx(docx[lang]) if lang in docx else {}

        for n in (1, 2, 3):
            qid = f"{lang}-story{n}"
            story = stories.get(n) or f"[{name} survey, story {n}. The story text is not in the provided survey documents.]"
            answers = []
            for r in rows:
                text = clean(r["data"].get(text_f.format(n=n)))
                if not text:
                    continue
                meta = respondent_meta(r, lang)
                if clean(r["data"].get(know_f.format(n=n))):
                    meta["knowledge"] = clean(r["data"].get(know_f.format(n=n)))
                if clean(r["data"].get(conf_f.format(n=n))):
                    meta["confidence"] = clean(r["data"].get(conf_f.format(n=n)))
                answers.append({"id": f"{r['id']}:story{n}", "text": text, "language": lang, "source": "human", **meta})
            questions.append({
                "id": qid,
                "title": f"{lang.upper()} · Story {n} · guess the idiom",
                "language": lang,
                "text": f"{story}\n\n{GUESS_PROMPT[lang]}",
                "answers": answers,
            })

        for i, (field, proverb) in enumerate(WRITING[lang], start=1):
            qid = f"{lang}-write{i}"
            if proverb:
                text = WRITING_PROMPT[lang].format(p=proverb)
                title = f"{lang.upper()} · Write a story · {proverb}"
            else:
                text = f"[{name} survey, writing task {i}: write a short story that expresses a given proverb. The proverb is not in the provided survey documents.]"
                title = f"{lang.upper()} · Write a story · task {i}"
            answers = []
            for r in rows:
                t = clean(r["data"].get(field))
                if t:
                    answers.append({"id": f"{r['id']}:write{i}", "text": t, "language": lang, "source": "human", **respondent_meta(r, lang)})
            questions.append({"id": qid, "title": title, "language": lang, "text": text, "answers": answers})

    # Stories 1 and 3 are the same story in every language; story 2 differs per language.
    for n in (1, 3):
        for lang in ("cs", "az", "tr"):
            relations.append({"source": f"en-story{n}", "target": f"{lang}-story{n}", "type": "TRANSLATION"})
    # The first writing prompt is the local equivalent of "the grass is always greener".
    for lang in ("az", "tr"):
        relations.append({"source": "en-write1", "target": f"{lang}-write1", "type": "INSPIRED"})

    return {"dataset_name": "Idiom survey (cs, az, tr, en)", "questions": questions, "relations": relations}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--responses-dir", type=Path, required=True)
    ap.add_argument("--docx", action="append", default=[], help="lang=path, e.g. en=SurveyEngV7.docx")
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("idiom_survey.json"))
    args = ap.parse_args()
    docx = {}
    for item in args.docx:
        lang, _, path = item.partition("=")
        docx[lang] = Path(path).expanduser()
    data = convert(args.responses_dir.expanduser(), docx)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for q in data["questions"]:
        print(f"{q['id']:12} {len(q['answers']):4}  {q['title']}")
    print(f"{sum(len(q['answers']) for q in data['questions'])} answers, {len(data['questions'])} questions -> {args.out}")


if __name__ == "__main__":
    main()
