import hashlib
import json
import logging
import os
import random
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

MONTHS_MAP = {
    "jan": "January", "feb": "February", "mar": "March", "apr": "April",
    "may": "May", "jun": "June", "june": "June", "jul": "July", "july": "July",
    "aug": "August", "sep": "September", "sept": "September", "oct": "October",
    "nov": "November", "dec": "December"
}

CHAPTER_TITLES = {
    "1": "Ch 1: Nature & Scope of Business Economics",
    "2": "Ch 2: Theory of Demand & Supply",
    "3": "Ch 3: Theory of Production & Cost",
    "4": "Ch 4: Price Determination in Markets",
    "5": "Ch 5: Business Cycles",
    "6": "Ch 6: Determination of National Income",
    "7": "Ch 7: Public Finance",
    "8": "Ch 8: Money Market",
    "9": "Ch 9: International Trade",
    "10": "Ch 10: Indian Economy",
}

ECONOMICS_KEYWORDS = [
    "economics", "economy", "eco", "business", "chapter", "ch",
    "demand", "supply", "production", "market", "income", "trade",
    "mtp", "rtp", "pyq", "exam", "jan", "feb", "mar", "apr", "may",
    "jun", "jul", "aug", "sep", "oct", "nov", "dec", "sept", "july", "june"
]

ACCOUNTS_KEYWORDS = [
    "account", "accounts", "accounting", "acc", "tf", "true", "false",
    "truefalse", "true_false", "quiz", "ledger", "journal", "balance"
]

QUANT_KEYWORDS = [
    "maths", "math", "mathematics", "stats", "statistics", "quantitative",
    "quant", "qa", "aptitude", "numerical", "calculation"
]

class QuestionsManager:
    def __init__(self, data_dir: str = "data"):
        self.data_dir = Path(data_dir)
        self.questions: List[Dict[str, Any]] = []
        self.questions_by_source: Dict[str, List[Dict[str, Any]]] = {}
        self.economics_sources: List[str] = []
        self.accounts_sources: List[str] = []
        self.quant_sources: List[str] = []
        self.load_questions()

    def detect_subject_category(self, filename: str) -> str:
        filename_lower = filename.lower()
        for keyword in ACCOUNTS_KEYWORDS:
            if keyword in filename_lower:
                return "accounts"
        for keyword in QUANT_KEYWORDS:
            if keyword in filename_lower:
                return "quant"
        for keyword in ECONOMICS_KEYWORDS:
            if keyword in filename_lower:
                return "economics"
        return "economics"

    def format_source_title(self, source: str) -> str:
        s = source.strip()
        if s == "accounts_tf_last_20_attempts":
            return "Accounts: Past 20 Attempts (Exam T/F)"
        elif s == "accounts_tf":
            return "Accounts: Study Material (Module T/F)"
        elif s in ["accounts_all", "all_accounts"]:
            return "Accounts: Complete T/F Bank"
        elif any(k in s.lower() for k in ["account", "tf", "true_false", "quiz_questions"]):
            return "Accounts T/F"

        ch_match = re.match(r"^(?:chapter|ch)[_\s]*(\d+)", s, re.I)
        if ch_match:
            ch_num = ch_match.group(1)
            return CHAPTER_TITLES.get(ch_num, f"Chapter {ch_num}")
            
        exam_match = re.match(r"^([a-zA-Z0-9_\(\)]+)[_\s]*(\d{2,4})?$", s)
        if exam_match:
            clean_name = s.replace("_", " ")
            return f"{clean_name.upper()} Paper"

        return s.replace("_", " ").title()

    def parse_txt_content(self, content: str, source_name: str) -> List[Dict[str, Any]]:
        clean_content = re.sub(r"```(?:text)?", "", content)
        blocks = re.split(r"\n\s*---\s*\n|\n\s*===\s*\n", clean_content)
        parsed = []

        for block in blocks:
            lines = [l.strip() for l in block.strip().split("\n") if l.strip()]
            if not lines:
                continue

            q_text = ""
            options = []
            ans_char = ""
            explanation = ""
            subject = "CA Foundation"

            for line in lines:
                if re.match(r"^(?:Q\s*\d*[:\.\)]?|QQ+[:\.\)]?|Question:?|:?\s*\d+[\.\)])\s*", line, re.I):
                    q_text = re.sub(r"^(?:Q\s*\d*[:\.\)]?|QQ+[:\.\)]?|Question:?|:?\s*\d+[\.\)])\s*", "", line, flags=re.I).strip()
                elif re.match(r"^[A-Da-d][\)\.]\s*", line):
                    opt_text = re.sub(r"^[A-Da-d][\)\.]\s*", "", line).strip()
                    options.append(opt_text)
                elif re.match(r"^(?:Ans:?|Answer:?)\s*", line, re.I):
                    ans_char = re.sub(r"^(?:Ans:?|Answer:?)\s*", "", line, flags=re.I).strip().upper()
                elif re.match(r"^(?:Exp:?|Explanation:?)\s*", line, re.I):
                    explanation = re.sub(r"^(?:Exp:?|Explanation:?)\s*", "", line, flags=re.I).strip()
                elif re.match(r"^(?:Sub:?|Subject:?)\s*", line, re.I):
                    subject = re.sub(r"^(?:Sub:?|Subject:?)\s*", "", line, flags=re.I).strip()

            char_map = {"A": 0, "B": 1, "C": 2, "D": 3}
            clean_ans = ans_char[0] if ans_char else "A"
            correct_id = char_map.get(clean_ans, 0)

            if correct_id >= len(options):
                correct_id = 0

            if q_text and len(options) >= 2:
                q_hash = hashlib.md5(q_text.encode("utf-8")).hexdigest()[:10]
                parsed.append({
                    "id": f"Q_{q_hash}",
                    "source": source_name,
                    "subject": subject,
                    "question": q_text,
                    "options": options,
                    "correct_option_id": correct_id,
                    "explanation": explanation,
                })
        return parsed

    def load_questions(self) -> bool:
        all_questions = []
        source_dict = {}

        self.economics_sources.clear()
        self.accounts_sources.clear()
        self.quant_sources.clear()

        if not self.data_dir.exists():
            self.data_dir.mkdir(parents=True, exist_ok=True)

        subject_folders = {
            "economics": self.data_dir / "economics",
            "accounts": self.data_dir / "accounts", 
            "quant": self.data_dir / "quant"
        }

        for subject, folder_path in subject_folders.items():
            if folder_path.exists() and folder_path.is_dir():
                for txt_file in folder_path.glob("*.txt"):
                    try:
                        with open(txt_file, "r", encoding="utf-8") as f:
                            parsed = self.parse_txt_content(f.read(), txt_file.stem)
                            source_dict[txt_file.stem] = parsed
                            all_questions.extend(parsed)

                            if subject == "economics":
                                self.economics_sources.append(txt_file.stem)
                            elif subject == "accounts":
                                self.accounts_sources.append(txt_file.stem)
                            elif subject == "quant":
                                self.quant_sources.append(txt_file.stem)
                    except Exception as e:
                        logger.error(f"Error reading {txt_file}: {e}")

                for json_file in folder_path.glob("*.json"):
                    try:
                        with open(json_file, "r", encoding="utf-8") as f:
                            json_data = json.load(f)
                            if isinstance(json_data, list):
                                parsed_json = []
                                for item in json_data:
                                    if item.get("question") and isinstance(item.get("options"), list):
                                        if "id" not in item:
                                            item["id"] = "Q_" + hashlib.md5(item["question"].encode()).hexdigest()[:10]
                                        item["source"] = json_file.stem
                                        parsed_json.append(item)
                                        all_questions.append(item)
                                source_dict[json_file.stem] = parsed_json

                                if subject == "economics":
                                    self.economics_sources.append(json_file.stem)
                                elif subject == "accounts":
                                    self.accounts_sources.append(json_file.stem)
                                elif subject == "quant":
                                    self.quant_sources.append(json_file.stem)
                    except Exception as e:
                        logger.error(f"Error reading {json_file}: {e}")

        unique_dict = {}
        for q in all_questions:
            if 2 <= len(q["options"]) <= 10:
                unique_dict[q["id"]] = q

        self.questions = list(unique_dict.values())
        self.questions_by_source = source_dict
        return len(self.questions) > 0

    def get_available_chapters(self) -> List[Tuple[str, str, int]]:
        ch_list = []
        for src, q_list in self.questions_by_source.items():
            if re.match(r"^(?:chapter|ch)", src, re.I):
                title = self.format_source_title(src)
                ch_match = re.search(r"\d+", src)
                num = int(ch_match.group()) if ch_match else 999
                ch_list.append((num, src, title, len(q_list)))
        ch_list.sort(key=lambda x: x[0])
        return [(src, title, count) for _, src, title, count in ch_list]

    def get_available_pyqs(self) -> List[Tuple[str, str, int]]:
        pyq_list = []
        for src in self.economics_sources:
            if re.match(r"^(?:chapter|ch)", src, re.I):
                continue
            q_list = self.questions_by_source.get(src, [])
            if q_list:
                title = self.format_source_title(src)
                pyq_list.append((src, title, len(q_list)))
        pyq_list.sort(key=lambda x: x[0])
        return pyq_list

    def get_accounts_questions(self) -> List[Dict[str, Any]]:
        acc_pool = []
        for src in self.accounts_sources:
            acc_pool.extend(self.questions_by_source.get(src, []))
        return acc_pool

    def get_quant_questions(self) -> List[Dict[str, Any]]:
        quant_pool = []
        for src in self.quant_sources:
            quant_pool.extend(self.questions_by_source.get(src, []))
        return quant_pool

    def get_economics_questions(self) -> List[Dict[str, Any]]:
        eco_pool = []
        for src in self.economics_sources:
            eco_pool.extend(self.questions_by_source.get(src, []))
        return eco_pool

    def get_total_count_for_target(self, target_key: str) -> int:
        if target_key in ["accounts_all", "all_accounts"]:
            return len(self.get_accounts_questions())
        elif target_key in ["quant_all", "all_quant"]:
            return len(self.get_quant_questions())
        elif target_key in self.questions_by_source:
            return len(self.questions_by_source[target_key])
        elif target_key in ["all", "all_mixed"]:
            return len(self.questions)
        elif target_key == "all_chapters":
            return len([q for q in self.questions if re.match(r"^(?:chapter|ch)", q.get("source", ""), re.I)])
        elif target_key == "all_pyqs":
            return len(self.get_economics_questions()) - len([q for q in self.questions if re.match(r"^(?:chapter|ch)", q.get("source", ""), re.I)])
        else:
            return len([q for q in self.questions if target_key.lower() in q.get("subject", "").lower()])

    def select_question(self, served_ids: set[str], subject: Optional[str] = None) -> tuple[Optional[Dict[str, Any]], bool]:
        if not self.questions:
            return None, False
        pool = self.questions
        if subject:
            filtered = [q for q in self.questions if subject.lower() in q.get("subject", "").lower()]
            if filtered:
                pool = filtered
        unserved = [q for q in pool if q["id"] not in served_ids]
        if not unserved:
            return random.choice(pool), True
        return random.choice(unserved), False

    def get_mocktest_questions(self, target_key: str, count: int) -> List[Dict[str, Any]]:
        if target_key in ["accounts_all", "all_accounts"]:
            pool = list(self.get_accounts_questions())
        elif target_key in ["quant_all", "all_quant"]:
            pool = list(self.get_quant_questions())
        elif target_key in self.questions_by_source:
            pool = list(self.questions_by_source[target_key])
        elif target_key in ["all", "all_mixed"]:
            pool = list(self.questions)
        elif target_key == "all_chapters":
            pool = [q for q in self.questions if re.match(r"^(?:chapter|ch)", q.get("source", ""), re.I)]
        elif target_key == "all_pyqs":
            pool = list(self.get_economics_questions())
            pool = [q for q in pool if not re.match(r"^(?:chapter|ch)", q.get("source", ""), re.I)]
        else:
            pool = [q for q in self.questions if target_key.lower() in q.get("subject", "").lower()]

        if not pool:
            pool = list(self.questions)

        random.shuffle(pool)
        return pool[:count]

    def get_stats(self) -> Dict[str, Any]:
        counts: Dict[str, int] = {}
        for q in self.questions:
            s = q.get("subject", "General")
            counts[s] = counts.get(s, 0) + 1
        return {"total": len(self.questions), "subjects": counts}
```[cite: 7, 11]

---