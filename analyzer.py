import re
from collections import Counter
from pathlib import Path

STOPWORDS = {
    "about", "above", "across", "after", "again", "against", "along", "also",
    "among", "another", "around", "because", "before", "being", "below",
    "between", "both", "build", "building", "candidate", "company", "could",
    "create", "creating", "daily", "deliver", "demonstrated", "description",
    "design", "develop", "developing", "driven", "during", "each", "ensure",
    "environment", "equivalent", "every", "excellent", "experience", "fast",
    "field", "focused", "from", "good", "great", "have", "having", "help",
    "ideal", "including", "into", "join", "knowledge", "large", "like",
    "looking", "make", "making", "more", "most", "must", "need", "other",
    "over", "part", "passion", "plus", "position", "preferred", "provide",
    "related", "required", "requirements", "responsibilities", "role",
    "seeking", "should", "skills", "some", "strong", "such", "support",
    "team", "teams", "than", "that", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "time", "tools", "understand",
    "understanding", "using", "very", "want", "well", "what", "when", "where",
    "which", "while", "will", "with", "within", "work", "working", "would",
    "year", "years", "your"
}

SKILLS = [
    "python", "java", "c++", "c#", "sql", "mysql", "postgresql", "sqlite",
    "html", "css", "javascript", "typescript", "react", "node.js", "flask",
    "django", "fastapi", "machine learning", "deep learning", "nlp",
    "natural language processing", "tensorflow", "pytorch", "scikit-learn",
    "pandas", "numpy", "matplotlib", "seaborn", "power bi", "tableau",
    "excel", "data analysis", "data visualization", "statistics",
    "data science", "big data", "hadoop", "spark", "aws", "azure", "gcp",
    "docker", "git", "github", "rest api", "api development", "linux",
    "communication", "teamwork", "problem solving", "project management",
    "data structures", "algorithms", "oop", "software testing"
]

def extract_text(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8", errors="ignore")
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("PDF support is unavailable. Install requirements.txt and try again.") from exc
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise ValueError("DOCX support is unavailable. Install requirements.txt and try again.") from exc
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs)
    raise ValueError("Unsupported file type.")

def clean_text(text):
    return re.sub(r"\s+", " ", text.lower()).strip()

def find_skills(text):
    normalized = clean_text(text)
    found = []
    for skill in SKILLS:
        # Match whole terms, while allowing punctuation in common technical names.
        pattern = r"(?<![a-z0-9])" + re.escape(skill) + r"(?![a-z0-9])"
        if re.search(pattern, normalized):
            found.append(skill)
    return sorted(set(found))

def _fallback_similarity(resume_text, job_text):
    """Compute pure-Python TF-IDF cosine similarity when scikit-learn is unavailable."""
    import math
    from collections import Counter

    def tokenize(text):
        return re.findall(r"[a-z0-9]+", text.lower())

    docs = [tokenize(resume_text), tokenize(job_text)]
    if not docs[0] or not docs[1]:
        return 0.0

    vocab = set(docs[0]) | set(docs[1])
    idf = {
        term: math.log(3.0 / (1 + sum(1 for doc in docs if term in doc))) + 1.0
        for term in vocab
    }
    vecs = []
    for doc in docs:
        counts = Counter(doc)
        total = len(doc)
        vecs.append({term: (counts[term] / total) * idf[term] for term in counts})

    dot = sum(vecs[0].get(t, 0.0) * vecs[1].get(t, 0.0) for t in vecs[0])
    norm0 = math.sqrt(sum(v * v for v in vecs[0].values()))
    norm1 = math.sqrt(sum(v * v for v in vecs[1].values()))
    if norm0 == 0.0 or norm1 == 0.0:
        return 0.0
    return dot / (norm0 * norm1)

def similarity_score(resume_text, job_text):
    """TF-IDF cosine similarity, with a safe fallback if ML dependencies are absent."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        matrix = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform(
            [resume_text, job_text]
        )
        return float(cosine_similarity(matrix[0:1], matrix[1:2])[0][0])
    except ImportError:
        return _fallback_similarity(resume_text, job_text)
    except ValueError:
        return 0.0

def _extract_missing_keywords(resume_text, job_description, excluded_skills, limit=6):
    """Return high-signal non-skill keywords from the job description absent from the resume."""
    resume_words = set(re.findall(r"[a-z]{4,}", resume_text.lower()))
    job_words = re.findall(r"[a-z]{4,}", job_description.lower())
    skill_tokens = {token for skill in excluded_skills for token in re.findall(r"[a-z]{4,}", skill.lower())}
    counts = Counter(
        w for w in job_words
        if w not in STOPWORDS and w not in resume_words and w not in skill_tokens
    )
    return [word for word, _ in counts.most_common(limit)]

def _build_improvement_guide(resume_text, job_description, score, text_similarity, matched, missing, word_count):
    """Generate actionable points and practical ideas when the match score is below 80%."""
    if score >= 80:
        return [], []

    points = []
    if missing:
        points.append({
            "title": "Close missing skill gaps honestly",
            "detail": (
                f"The job description references {', '.join(missing[:6])}. "
                "If you have used any of these in coursework or projects, add concrete examples; "
                "otherwise, prioritize learning the top 1-2 skills."
            ),
        })

    missing_keywords = _extract_missing_keywords(resume_text, job_description, set(matched) | set(missing))
    if missing_keywords and text_similarity < 0.45:
        points.append({
            "title": "Align wording with role terminology",
            "detail": (
                f"Terms like {', '.join(missing_keywords)} appear in the job post but not in your resume. "
                "Mirror the role's natural phrasing in your summary and bullet points where accurate."
            ),
        })

    if not re.search(r"(\b\d+%|\b\d+\+|\$\d+|\b\d+\s*(users|clients|projects|hours|days|months|records|datasets|models)\b)", resume_text, re.I):
        points.append({
            "title": "Quantify your results and impact",
            "detail": (
                "Add numbers to show scale and outcomes (for example: time saved, accuracy gained, "
                "dataset size processed, or number of users served)."
            ),
        })

    if word_count < 180:
        points.append({
            "title": "Expand thin project and experience details",
            "detail": (
                f"Your resume is currently {word_count} words. Elaborate on your top 2-3 projects "
                "with the problem solved, tools applied, and outcome achieved."
            ),
        })
    elif word_count > 850:
        points.append({
            "title": "Trim length for sharper focus",
            "detail": (
                f"At {word_count} words, key strengths can get diluted. Keep bullets concise and "
                "move role-relevant skills and projects toward the top."
            ),
        })

    if not re.search(r"(github\.com|linkedin\.com|portfolio|https?://)", resume_text, re.I):
        points.append({
            "title": "Include verifiable portfolio links",
            "detail": (
                "Add clickable links to your GitHub, portfolio, or LinkedIn so recruiters can "
                "quickly inspect live work and code."
            ),
        })

    if len(points) < 3:
        points.append({
            "title": "Prioritize role-relevant sections at the top",
            "detail": (
                "Lead with your most relevant skills, projects, and experience for this specific "
                "role so reviewers see the strongest fit within the first few seconds."
            ),
        })

    ideas = []
    if matched:
        ideas.append({
            "title": "Add a tailored 2-3 line career summary",
            "detail": (
                f"Open with a focused headline highlighting your proven strengths in "
                f"{', '.join(matched[:4])} and the exact problem domain of this role."
            ),
        })
    else:
        ideas.append({
            "title": "Add a targeted role summary at the top",
            "detail": (
                "Write a crisp 2-3 line summary connecting your background, core tools, "
                "and motivation directly to the target job role."
            ),
        })

    if missing:
        focus_skill = missing[0]
        anchor_skill = matched[0] if matched else "your core stack"
        ideas.append({
            "title": f"Build a mini-project featuring {focus_skill}",
            "detail": (
                f"Create a small, focused portfolio project combining {anchor_skill} with {focus_skill}, "
                "document the architecture in a README, and include screenshots or metrics."
            ),
        })
    else:
        ideas.append({
            "title": "Turn coursework or side work into case-study bullets",
            "detail": (
                "Structure each project around Context -> Tools Used -> Measurable Result "
                "to turn academic or practice work into compelling evidence."
            ),
        })

    ideas.append({
        "title": "Upgrade passive bullets with Action + Tool + Outcome",
        "detail": (
            "Rewrite generic lines like 'Worked on data tasks' into specific bullets such as "
            "'Cleaned 50k+ rows in Python and SQL to automate weekly KPI reporting.'"
        ),
    })

    ideas.append({
        "title": "Format cleanly for ATS and quick skimming",
        "detail": (
            "Use standard headings (Summary, Skills, Experience, Projects, Education), avoid "
            "text inside images or complex tables, and match exact tool spellings from the posting."
        ),
    })

    return points, ideas

def analyze_resume(resume_text, job_description):
    resume_skills = find_skills(resume_text)
    job_skills = find_skills(job_description)
    matched = sorted(set(resume_skills) & set(job_skills))
    missing = sorted(set(job_skills) - set(resume_skills))

    text_similarity = similarity_score(resume_text, job_description)
    skill_coverage = len(matched) / max(len(job_skills), 1)
    # Weighted score balances semantic text overlap and explicit skill coverage.
    score = round((0.45 * text_similarity + 0.55 * skill_coverage) * 100, 1)
    word_count = len(resume_text.split())

    suggestions = []
    if missing:
        suggestions.append("If you genuinely have experience with these skills, add specific evidence: " + ", ".join(missing[:8]) + ".")
    if not re.search(r"\b(project|developed|built|created|implemented)\b", resume_text, re.I):
        suggestions.append("Add a Projects section with the problem, tools used, and measurable outcome.")
    if not re.search(r"\b(intern|internship|experience|work experience)\b", resume_text, re.I):
        suggestions.append("Add relevant internship, volunteering, freelance, or practical experience if applicable.")
    if not re.search(r"\b(19|20)\d{2}\b", resume_text):
        suggestions.append("Check that education and experience dates are clearly listed.")
    if not suggestions:
        suggestions.append("Your resume contains several relevant signals. Improve it further with quantified achievements and concise project descriptions.")

    improvement_points, improvement_ideas = _build_improvement_guide(
        resume_text, job_description, score, text_similarity, matched, missing, word_count
    )

    return {
        "score": score,
        "text_similarity": round(text_similarity * 100, 1),
        "skill_coverage": round(skill_coverage * 100, 1),
        "resume_skills": resume_skills,
        "job_skills": job_skills,
        "matched_skills": matched,
        "missing_skills": missing,
        "suggestions": suggestions,
        "needs_improvement": score < 80,
        "improvement_points": improvement_points,
        "improvement_ideas": improvement_ideas,
        "word_count": word_count,
    }
