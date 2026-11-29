import datetime
import logging
from typing import Any, Dict, List, Optional
import certifi
from motor.motor_asyncio import AsyncIOMotorClient
import config

logger = logging.getLogger(__name__)

class Database:
    def __init__(self, mongo_uri: str = config.MONGO_URI):
        self.client = AsyncIOMotorClient(mongo_uri, tlsCAFile=certifi.where())
        self.db = self.client["quiz_bot_db"]
        
        # Collections
        self.chats = self.db["chats"]
        self.served_questions = self.db["served_questions"]
        self.reports = self.db["reports"]
        self.settings = self.db["system_settings"]
        self.active_polls = self.db["active_polls"]
        self.questions_col = self.db["questions_bank"]  # 🎯 New Collection for 8000+ Questions

    async def init_db(self) -> None:
        try:
            await self.chats.create_index("chat_id", unique=True)
            await self.served_questions.create_index([("chat_id", 1), ("question_id", 1)])
            await self.settings.create_index("key", unique=True)
            await self.active_polls.create_index("poll_id", unique=True)
            await self.active_polls.create_index("created_at")
            await self.questions_col.create_index("id", unique=True)
            await self.questions_col.create_index("subject")
            logger.info("✅ MongoDB Connected Successfully & Indexes Verified!")
        except Exception as e:
            logger.error(f"Error initializing MongoDB: {e}")

    # --- 🎯 MONGODB QUESTION BANK METHODS ---
    async def save_questions_batch(self, questions_list: List[Dict[str, Any]]) -> int:
        if not questions_list:
            return 0
        count = 0
        for q in questions_list:
            try:
                await self.questions_col.update_one(
                    {"id": q["id"]},
                    {"$set": q},
                    upsert=True
                )
                count += 1
            except Exception as e:
                logger.error(f"Error saving question {q.get('id')}: {e}")
        return count

    async def get_all_questions_from_db(self) -> List[Dict[str, Any]]:
        cursor = self.questions_col.find({}, {"_id": 0})
        return await cursor.to_list(length=None)

    async def clear_questions_bank(self) -> None:
        await self.questions_col.delete_many({})

    # --- EXISTING CHAT & SETTINGS METHODS ---
    async def register_or_update_chat(
        self, chat_id: int, title: str = "", chat_type: str = "group", is_active: Optional[bool] = None
    ) -> None:
        update_fields: Dict[str, Any] = {
            "chat_title": title,
            "chat_type": chat_type,
        }
        if is_active is not None:
            update_fields["is_active"] = 1 if is_active else 0

        set_on_insert: Dict[str, Any] = {
            "chat_id": chat_id,
            "interval_minutes": config.DEFAULT_QUIZ_INTERVAL_MINUTES,
        }
        if is_active is None:
            set_on_insert["is_active"] = 1

        await self.chats.update_one(
            {"chat_id": chat_id},
            {
                "$set": update_fields,
                "$setOnInsert": set_on_insert,
            },
            upsert=True,
        )

    async def set_chat_interval(self, chat_id: int, interval_minutes: int) -> None:
        await self.chats.update_one(
            {"chat_id": chat_id},
            {"$set": {"interval_minutes": interval_minutes, "is_active": 1}},
            upsert=True,
        )

    async def set_chat_active_status(self, chat_id: int, is_active: bool) -> None:
        await self.chats.update_one(
            {"chat_id": chat_id},
            {"$set": {"is_active": 1 if is_active else 0}},
        )

    async def delete_chat(self, chat_id: int) -> None:
        await self.chats.delete_one({"chat_id": chat_id})

    async def get_chat_settings(self, chat_id: int) -> Optional[Dict[str, Any]]:
        return await self.chats.find_one({"chat_id": chat_id})

    async def get_all_active_chats(self) -> List[Dict[str, Any]]:
        cursor = self.chats.find({"is_active": 1})
        return await cursor.to_list(length=None)

    async def get_all_broadcast_chats(self) -> List[Dict[str, Any]]:
        cursor = self.chats.find({})
        return await cursor.to_list(length=None)

    async def get_system_stats(self) -> Dict[str, int]:
        total_users = await self.chats.count_documents({"chat_type": "private"})
        active_groups = await self.chats.count_documents({"chat_type": {"$in": ["group", "supergroup"]}, "is_active": 1})
        return {
            "total_users": total_users,
            "active_groups": active_groups,
        }

    async def record_served_question(self, chat_id: int, question_id: str) -> None:
        await self.served_questions.insert_one({
            "chat_id": chat_id,
            "question_id": question_id,
            "served_at": datetime.datetime.now(datetime.timezone.utc),
        })

    async def get_served_question_ids(self, chat_id: int) -> set[str]:
        cursor = self.served_questions.find({"chat_id": chat_id}, {"question_id": 1, "_id": 0})
        docs = await cursor.to_list(length=None)
        return {doc["question_id"] for doc in docs if "question_id" in doc}

    async def reset_served_questions_for_chat(self, chat_id: int) -> None:
        await self.served_questions.delete_many({"chat_id": chat_id})

    async def add_report(
        self, chat_id: int, chat_title: str, user_id: int, user_name: str, question_text: str, reason: str
    ) -> str:
        res = await self.reports.insert_one({
            "chat_id": chat_id,
            "chat_title": chat_title,
            "user_id": user_id,
            "user_name": user_name,
            "question_text": question_text,
            "reason": reason,
            "created_at": datetime.datetime.now(datetime.timezone.utc),
        })
        return str(res.inserted_id)[-6:]

    async def save_active_poll(self, poll_id: str, chat_id: int, message_id: int) -> None:
        await self.active_polls.update_one(
            {"poll_id": poll_id},
            {
                "$set": {
                    "poll_id": poll_id,
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "created_at": datetime.datetime.now(datetime.timezone.utc),
                }
            },
            upsert=True,
        )

    async def get_expired_polls(self, hours: int = 24) -> List[Dict[str, Any]]:
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)
        cursor = self.active_polls.find({"created_at": {"$lt": cutoff}})
        return await cursor.to_list(length=None)

    async def remove_active_poll(self, poll_id: str) -> None:
        await self.active_polls.delete_one({"poll_id": poll_id})
```[cite: 4]

---

### 2. `questions_loader.py` (MongoDB Synchronized Loader)
Yeh file memory mein questions ko MongoDB se load karegi, aur naye questions aane par unhein database mein save bhi karegi.

```python
import hashlib
import json
import logging
import random
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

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

class QuestionsManager:
    def __init__(self):
        self.questions: List[Dict[str, Any]] = []
        self.questions_by_source: Dict[str, List[Dict[str, Any]]] = {}
        self.economics_sources: List[str] = []
        self.accounts_sources: List[str] = []
        self.quant_sources: List[str] = []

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

    def categorize_and_load(self, all_questions_list: List[Dict[str, Any]]) -> None:
        source_dict = {}
        self.economics_sources.clear()
        self.accounts_sources.clear()
        self.quant_sources.clear()

        for q in all_questions_list:
            src = q.get("source", "general")
            if src not in source_dict:
                source_dict[src] = []
            source_dict[src].append(q)

        for src in source_dict.keys():
            src_lower = src.lower()
            if any(k in src_lower for k in ["account", "acc", "tf"]):
                if src not in self.accounts_sources:
                    self.accounts_sources.append(src)
            elif any(k in src_lower for k in ["math", "stat", "quant", "qa"]):
                if src not in self.quant_sources:
                    self.quant_sources.append(src)
            else:
                if src not in self.economics_sources:
                    self.economics_sources.append(src)

        self.questions = all_questions_list
        self.questions_by_source = source_dict
        logger.info(f"✅ Loaded {len(self.questions)} questions into memory from MongoDB!")

    async def sync_from_db(self, db_instance) -> None:
        db_questions = await db_instance.get_all_questions_from_db()
        self.categorize_and_load(db_questions)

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
