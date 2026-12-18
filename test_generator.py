"""Builds a qualifying test from the candidate's role, qualification, experience and skills."""
import random
import re

from .question_bank import BANK, ROLE_TOPICS, SKILL_TO_TOPIC

CS_DEGREE_RE = re.compile(r"b\.?\s?tech|b\.?\s?e\b|m\.?\s?tech|mca|bca|computer|information technology|\bit\b|b\.?\s?sc", re.I)


def _level_weights(years, is_fresher):
    if is_fresher or not years:
        return {1: 0.6, 2: 0.4, 3: 0.0}
    if years < 3:
        return {1: 0.3, 2: 0.5, 3: 0.2}
    if years < 6:
        return {1: 0.1, 2: 0.5, 3: 0.4}
    return {1: 0.0, 2: 0.4, 3: 0.6}


def _pick_level(weights, rng):
    r, acc = rng.random(), 0.0
    for lvl, w in weights.items():
        acc += w
        if r <= acc:
            return lvl
    return 2


def plan_topics(profile):
    """Return ordered [(topic, weight)] for this candidate."""
    topics = {}
    for t in ROLE_TOPICS.get(profile.target_role or "", []):
        topics[t] = 3  # role topics weigh the most
    for skill in profile.skills or []:
        t = SKILL_TO_TOPIC.get(skill.strip().lower())
        if t and t not in topics:
            topics[t] = 1
    if not topics:  # unknown role and unmapped skills
        topics = {"Web & APIs": 2, "Data Structures": 2}
    if profile.qualification and CS_DEGREE_RE.search(profile.qualification):
        topics.setdefault("CS Fundamentals", 1)
    # keep it focused: the 6 heaviest topics
    return sorted(topics.items(), key=lambda kv: -kv[1])[:6]


def generate_test(profile, total=20, seed=None):
    rng = random.Random(seed)
    weights = _level_weights(profile.experience_years, profile.is_fresher)
    aptitude_n = 4 if (profile.is_fresher or not profile.experience_years) else 2
    topic_plan = plan_topics(profile)

    pools = {t: list(enumerate(BANK[t])) for t, _ in topic_plan + [("Aptitude", 0)]}
    for p in pools.values():
        rng.shuffle(p)
    used = {t: set() for t in pools}

    def take(topic):
        pool = [item for item in pools[topic] if item[0] not in used[topic]]
        if not pool:
            return None
        want = _pick_level(weights, rng)
        # nearest level to the one we want
        pool.sort(key=lambda it: abs(it[1][0] - want))
        idx, (lvl, q, options) = pool[0]
        used[topic].add(idx)
        opts = list(options)
        correct = opts[0]
        rng.shuffle(opts)
        return {"id": f"{re.sub(r'[^a-z]', '', topic.lower())}-{idx}", "topic": topic, "level": lvl,
                "question": q, "options": opts, "answer": opts.index(correct)}

    questions = []
    for _ in range(aptitude_n):
        q = take("Aptitude")
        if q:
            questions.append(q)

    # weighted round-robin over the planned topics
    order = [t for t, w in topic_plan for _ in range(w)]
    while len(questions) < total and order:
        progressed = False
        for t in order:
            if len(questions) >= total:
                break
            q = take(t)
            if q:
                questions.append(q)
                progressed = True
        if not progressed:
            break

    rng.shuffle(questions)
    topics = sorted({q["topic"] for q in questions})
    return questions, topics


def public_questions(questions):
    return [{"id": q["id"], "topic": q["topic"], "question": q["question"], "options": q["options"]}
            for q in questions]


def score_test(questions, answers):
    answers = answers or {}
    correct, breakdown = 0, {}
    for q in questions:
        b = breakdown.setdefault(q["topic"], {"correct": 0, "total": 0})
        b["total"] += 1
        try:
            given = int(answers.get(q["id"]))
        except (TypeError, ValueError):
            continue
        if given == q["answer"]:
            correct += 1
            b["correct"] += 1
    total = len(questions)
    percent = round(correct * 100.0 / total, 2) if total else 0.0
    return correct, total, percent, breakdown
