"""
Demo data seeding.

Extracted from ``main.py``, where it was a 140-line inline function that ran on
every import. It is now idempotent **per record** (see :func:`_insert_missing`),
so an existing or partially-populated database converges to the full demo dataset
instead of being skipped wholesale — and it seeds what the new subsystems need:
learning-material text for the RAG corpus, question explanations, and explicit
exam assignments.

Demo passwords come from configuration and are refused in production.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ai.rag.ingest import ingest_all
from auth.security import hash_password
from core.config import settings
from models.domain import (
    ExamAssignmentDB,
    ExamDB,
    LearningMaterialDB,
    ModuleDB,
    QuestionDB,
    UserDB,
    timestamp_str,
)

logger = logging.getLogger(__name__)


def _insert_missing(db: Session, model: Any, rows: List[Any]) -> int:
    """Insert only the rows whose primary key is absent.

    Per-record rather than per-table idempotency. The original guard was
    ``if db.query(Model).count() > 0: return`` â€” which means a database holding
    even one legacy row silently skips the *entire* seed set, so an upgraded
    installation never receives the new questions, materials or exams and the
    demo looks broken for reasons that have nothing to do with the code.
    """
    inserted = 0
    for row in rows:
        if db.get(model, row.id) is None:
            db.add(row)
            inserted += 1
    if inserted:
        db.flush()
    return inserted


NORMALIZATION_TEXT = """
Database Normalization

Normalization is the process of organising the columns and tables of a relational
database to minimise data redundancy and avoid update anomalies. Each normal form
imposes progressively stricter rules on the functional dependencies permitted
within a relation.

First Normal Form (1NF)

A relation is in first normal form when every attribute holds only atomic values
and the relation contains no repeating groups. A table that stores several phone
numbers in a single comma-separated column violates 1NF, because the column is
not atomic.

Second Normal Form (2NF)

A relation is in second normal form when it is already in 1NF and every non-key
attribute is fully functionally dependent on the entire primary key. 2NF
therefore eliminates partial dependencies. Partial dependencies can only occur
when the primary key is composite, so a relation whose primary key is a single
attribute and which is in 1NF is automatically in 2NF.

Third Normal Form (3NF)

A relation is in third normal form when it is in 2NF and no non-key attribute is
transitively dependent on the primary key. A transitive dependency exists when a
non-key attribute determines another non-key attribute. Eliminating transitive
dependencies is precisely what distinguishes 3NF from 2NF, and confusing the two
is the single most common error on this topic: 2NF removes partial dependencies,
3NF removes transitive ones.

Boyce-Codd Normal Form (BCNF)

BCNF is a stricter form of 3NF in which every determinant must be a candidate
key. A relation can satisfy 3NF and still violate BCNF when it has overlapping
candidate keys.
"""

TRANSACTIONS_TEXT = """
Transactions and the ACID Properties

A transaction is a single logical unit of work against a database. To preserve
integrity, a database management system guarantees four properties, known by the
acronym ACID.

Atomicity

A transaction is all-or-nothing. Either every operation within it takes effect,
or none does. If a transfer debits one account and the system fails before the
matching credit, atomicity requires the debit to be rolled back.

Consistency

A transaction moves the database from one valid state to another, preserving
every declared constraint and invariant.

Isolation

Concurrently executing transactions must not observe one another's intermediate
state. Weaker isolation levels permit specific anomalies: read-uncommitted
permits dirty reads, read-committed prevents dirty reads but permits
non-repeatable reads, and repeatable-read still permits phantom reads. Only
serializable isolation prevents all three.

Durability

Once a transaction commits, its effects survive any subsequent failure, normally
guaranteed by a write-ahead log flushed to non-volatile storage before the commit
is acknowledged.
"""

TRAVERSAL_TEXT = """
Graph Traversal: Breadth-First and Depth-First Search

Graph traversal visits every reachable vertex in a graph exactly once. The two
fundamental strategies differ only in the order in which discovered vertices are
expanded, and therefore only in the data structure used to hold the frontier.

Breadth-First Search

Breadth-first search expands vertices in order of increasing distance from the
source, using a FIFO queue as its frontier. Because it explores every vertex at
distance k before any vertex at distance k+1, BFS finds the shortest path in an
unweighted graph. Its time complexity is O(V + E).

Depth-First Search

Depth-first search follows a single path as deep as possible before backtracking,
using a LIFO stack as its frontier (or, equivalently, the call stack in a
recursive formulation). DFS does not find shortest paths, but it underpins cycle
detection, topological sorting, and strongly-connected-component algorithms. Its
time complexity is also O(V + E).

Choosing Between Them

Use BFS when the goal is a shortest or minimum-hop path in an unweighted graph.
Use DFS when the structure of the exploration itself matters â€” detecting cycles,
ordering dependencies, or exhaustively searching a state space. The choice of
queue versus stack is the entire difference between the two algorithms.
"""

DESIGN_PATTERNS_TEXT = """
Software Design Patterns

A design pattern is a reusable solution to a commonly recurring problem in
software design. Patterns are conventionally grouped into three families.

Creational Patterns

Creational patterns govern object instantiation. The Singleton pattern ensures a
class has exactly one instance and provides a single global access point to it,
which is appropriate for a shared resource such as a connection pool but is
frequently overused. The Factory Method pattern defers the choice of concrete
class to a subclass, while the Builder pattern separates the construction of a
complex object from its representation.

Structural Patterns

Structural patterns compose objects into larger structures. The Adapter pattern
converts one interface into another so incompatible classes can collaborate. The
Decorator pattern attaches additional responsibilities to an object dynamically,
without subclassing.

Behavioural Patterns

Behavioural patterns concern communication between objects. The Observer pattern
defines a one-to-many dependency so that when one object changes state, all its
dependents are notified automatically. The Strategy pattern encapsulates
interchangeable algorithms behind a common interface.
"""


def _seed_users(db: Session) -> int:
    """Seed the demo accounts.

    Per-record, so an existing installation gains any newly-added demo account
    without its existing users being touched — in particular, nobody's password
    is ever reset by seeding.
    """
    if settings.is_production:
        logger.warning("Refusing to seed demo accounts in production.")
        return 0

    admin_password = hash_password(settings.SEED_ADMIN_PASSWORD)
    demo_password = hash_password(settings.SEED_DEMO_PASSWORD)

    users = [
        UserDB(
            id="admin-001",
            email="admin@university.edu",
            full_name="Yomal Bimsara Wijesuriya",
            hashed_password=admin_password,
            role="Admin",
            status="Approved",
            department="Information Technology",
            university_id="ADM-1001",
            created_at="2026-01-01",
        ),
        UserDB(
            id="lec-001",
            email="john.smith@university.edu",
            full_name="Dr. John Smith",
            hashed_password=demo_password,
            role="Lecturer",
            status="Approved",
            department="Software Engineering",
            university_id="EMP-4050",
            created_at="2026-02-15",
        ),
        UserDB(
            id="lec-002",
            email="sarah.connor@university.edu",
            full_name="Dr. Sarah Connor",
            hashed_password=demo_password,
            role="Lecturer",
            status="Pending",
            department="Cyber Security",
            university_id="EMP-4099",
            created_at="2026-07-24",
        ),
        UserDB(
            id="lec-003",
            email="alan.turing@university.edu",
            full_name="Dr. Alan Turing",
            hashed_password=demo_password,
            role="Lecturer",
            status="Pending",
            department="Computer Science",
            university_id="EMP-4102",
            created_at="2026-07-25",
        ),
        UserDB(
            id="stu-001",
            email="jane.smith@student.edu",
            full_name="Jane Smith",
            hashed_password=demo_password,
            role="Student",
            status="Approved",
            department="Software Engineering",
            university_id="IT21005678",
            created_at="2026-03-01",
        ),
        UserDB(
            id="stu-002",
            email="john.doe@student.edu",
            full_name="John Doe",
            hashed_password=demo_password,
            role="Student",
            status="Approved",
            department="Computer Science",
            university_id="IT21001234",
            created_at="2026-03-02",
        ),
    ]
    return _insert_missing(db, UserDB, users)


def _seed_modules(db: Session) -> int:
    modules = [
        ModuleDB(
            id="se3040",
            code="SE3040",
            name="Software Engineering",
            semester="Semester 2",
            year="Year 3",
            credits=3,
            department="Software Engineering",
            description=(
                "Core software design and testing methodologies, covering the software "
                "development lifecycle, agile practices, architecture, and design patterns."
            ),
            learning_outcomes=(
                "Understand design patterns\nMaster Agile practices\n"
                "Design software architecture\nApply automated testing"
            ),
            status="Active",
            students_count=120,
            progress=62,
            lecturer_id="lec-001",
            lecturer_name="Dr. John Smith",
            last_updated="2026-07-24",
        ),
        ModuleDB(
            id="cs301",
            code="CS301",
            name="Advanced Data Structures",
            semester="Semester 2",
            year="Year 3",
            credits=4,
            department="Computer Science",
            description=(
                "Deep dive into trees, graphs, hashing and dynamic programming, with "
                "rigorous analysis of time and space complexity."
            ),
            learning_outcomes=(
                "Analyse algorithmic complexity\nImplement self-balancing trees\n"
                "Solve graph traversal problems\nApply dynamic programming"
            ),
            status="Active",
            students_count=95,
            progress=45,
            lecturer_id="lec-003",
            lecturer_name="Dr. Alan Turing",
            last_updated="2026-07-20",
        ),
        ModuleDB(
            id="cs303",
            code="CS303",
            name="Database Systems",
            semester="Semester 1",
            year="Year 3",
            credits=3,
            department="Computer Science",
            description=(
                "Relational database design, normalization, SQL optimisation, and "
                "transaction management."
            ),
            learning_outcomes=(
                "Design relational schemas\nMaster SQL queries\n"
                "Normalise database tables\nManage transactions and concurrency"
            ),
            status="Active",
            students_count=127,
            progress=80,
            lecturer_id="lec-001",
            lecturer_name="Dr. John Smith",
            last_updated="2026-07-28",
        ),
    ]
    return _insert_missing(db, ModuleDB, modules)


def _seed_materials(db: Session) -> int:
    """Seed learning materials *with extracted text* so the RAG corpus is usable."""
    materials = [
        LearningMaterialDB(
            id="mat-cs303-norm",
            module_id="cs303",
            title="Lecture 04: Database Normalization",
            type="PDF",
            size="2.4 MB",
            date="10 June 2026",
            topic="Normalization",
            content_text=NORMALIZATION_TEXT,
        ),
        LearningMaterialDB(
            id="mat-cs303-txn",
            module_id="cs303",
            title="Lecture 07: Transactions and ACID",
            type="PDF",
            size="1.9 MB",
            date="24 June 2026",
            topic="Transactions",
            content_text=TRANSACTIONS_TEXT,
        ),
        LearningMaterialDB(
            id="mat-cs301-graph",
            module_id="cs301",
            title="Lecture 09: Graph Traversal",
            type="PDF",
            size="3.1 MB",
            date="02 July 2026",
            topic="Graph Traversal",
            content_text=TRAVERSAL_TEXT,
        ),
        LearningMaterialDB(
            id="mat-se3040-patterns",
            module_id="se3040",
            title="Lecture 05: Design Patterns",
            type="PDF",
            size="2.7 MB",
            date="18 June 2026",
            topic="Design Patterns",
            content_text=DESIGN_PATTERNS_TEXT,
        ),
    ]
    return _insert_missing(db, LearningMaterialDB, materials)


def _q(
    qid: str,
    module_code: str,
    module_name: str,
    topic: str,
    difficulty: str,
    marks: int,
    text: str,
    options: List[str],
    answer: str,
    explanation: str,
) -> QuestionDB:
    return QuestionDB(
        id=qid,
        module_code=module_code,
        module_name=module_name,
        topic=topic,
        difficulty=difficulty,
        type="MCQ",
        marks=marks,
        text=text,
        options=json.dumps(options),
        correct_answer=answer,
        explanation=explanation,
        created_date="2026-07-20",
    )


def _seed_questions(db: Session) -> int:
    """Seed a question bank wide enough for adaptive selection to be meaningful."""
    questions = [
        # â”€â”€ CS303 Database Systems â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _q("Q1025", "CS303", "Database Systems", "Normalization", "Intermediate", 5,
           "Which normal form eliminates transitive dependencies?",
           ["1NF", "2NF", "3NF", "BCNF"], "3NF",
           "3NF removes transitive dependencies, where a non-key attribute depends on "
           "another non-key attribute. 2NF only removes partial dependencies on a "
           "composite key."),
        _q("Q1026", "CS303", "Database Systems", "Normalization", "Beginner", 2,
           "What does First Normal Form (1NF) require?",
           ["Atomic values with no repeating groups", "No partial dependencies",
            "No transitive dependencies", "Every determinant is a candidate key"],
           "Atomic values with no repeating groups",
           "1NF requires every attribute to hold a single atomic value, with no "
           "repeating groups such as a comma-separated list."),
        _q("Q1027", "CS303", "Database Systems", "Normalization", "Advanced", 10,
           "A relation is in 3NF but not BCNF. What must be true?",
           ["It has a transitive dependency",
            "A determinant exists that is not a candidate key",
            "It has a partial dependency",
            "Its primary key is composite"],
           "A determinant exists that is not a candidate key",
           "BCNF requires every determinant to be a candidate key. A 3NF relation "
           "violating BCNF has overlapping candidate keys and a determinant that is "
           "not itself a candidate key."),
        _q("Q1028", "CS303", "Database Systems", "SQL", "Beginner", 2,
           "Which SQL command permanently removes a table and its structure?",
           ["DROP", "DELETE", "TRUNCATE", "REMOVE"], "DROP",
           "DROP removes the table definition and its data. DELETE and TRUNCATE remove "
           "rows but leave the table structure in place."),
        _q("Q1029", "CS303", "Database Systems", "SQL", "Intermediate", 5,
           "Which JOIN returns all rows from the left table even when there is no match?",
           ["INNER JOIN", "LEFT OUTER JOIN", "RIGHT OUTER JOIN", "CROSS JOIN"],
           "LEFT OUTER JOIN",
           "A LEFT OUTER JOIN preserves every row from the left table, filling "
           "unmatched right-hand columns with NULL."),
        _q("Q1030", "CS303", "Database Systems", "Transactions", "Intermediate", 5,
           "What does ACID stand for in database transactions?",
           ["Atomicity, Consistency, Isolation, Durability",
            "Atomicity, Concurrency, Isolation, Durability",
            "Accuracy, Consistency, Isolation, Durability",
            "Atomicity, Consistency, Integrity, Durability"],
           "Atomicity, Consistency, Isolation, Durability",
           "ACID is Atomicity, Consistency, Isolation and Durability â€” the four "
           "guarantees a DBMS provides for transactions."),
        _q("Q1031", "CS303", "Database Systems", "Transactions", "Advanced", 10,
           "Which isolation level prevents dirty reads but still permits non-repeatable reads?",
           ["Read Uncommitted", "Read Committed", "Repeatable Read", "Serializable"],
           "Read Committed",
           "Read Committed only reads committed data, eliminating dirty reads, but a "
           "row re-read in the same transaction may have changed â€” a non-repeatable read."),
        _q("Q1032", "CS303", "Database Systems", "Indexing", "Intermediate", 5,
           "Which index structure best supports range queries?",
           ["Hash index", "B+ tree index", "Bitmap index", "Inverted index"],
           "B+ tree index",
           "A B+ tree keeps keys in sorted order with linked leaves, so a range scan "
           "is a single traversal. A hash index supports only equality lookups."),

        # â”€â”€ CS301 Advanced Data Structures â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _q("Q2001", "CS301", "Advanced Data Structures", "Graph Traversal", "Beginner", 2,
           "Which data structure does Breadth-First Search use for its frontier?",
           ["Stack", "Queue", "Heap", "Set"], "Queue",
           "BFS uses a FIFO queue so vertices are expanded in order of increasing "
           "distance from the source. DFS uses a stack."),
        _q("Q2002", "CS301", "Advanced Data Structures", "Graph Traversal", "Intermediate", 5,
           "Why does BFS find the shortest path in an unweighted graph?",
           ["It explores all vertices at distance k before any at distance k+1",
            "It always follows the lowest-numbered edge first",
            "It uses a priority queue ordered by path cost",
            "It backtracks whenever it reaches a dead end"],
           "It explores all vertices at distance k before any at distance k+1",
           "BFS expands the frontier in distance order, so the first time it reaches a "
           "vertex it has done so by a minimum-hop path."),
        _q("Q2003", "CS301", "Advanced Data Structures", "Trees", "Intermediate", 5,
           "What is the time complexity of searching a balanced binary search tree?",
           ["O(1)", "O(log n)", "O(n)", "O(n log n)"], "O(log n)",
           "Each comparison halves the remaining search space, so the number of steps "
           "is proportional to the tree height, which is O(log n) when balanced."),
        _q("Q2004", "CS301", "Advanced Data Structures", "Trees", "Advanced", 10,
           "What is the worst-case height of an AVL tree with n nodes?",
           ["Exactly log2(n)", "About 1.44 * log2(n)", "About 2 * log2(n)", "n/2"],
           "About 1.44 * log2(n)",
           "The AVL balance condition bounds the height at roughly 1.44*log2(n) â€” "
           "looser than a perfectly balanced tree but still logarithmic."),
        _q("Q2005", "CS301", "Advanced Data Structures", "Hashing", "Beginner", 2,
           "Which technique resolves hash collisions by storing colliding entries in a list?",
           ["Separate chaining", "Linear probing", "Double hashing", "Cuckoo hashing"],
           "Separate chaining",
           "Separate chaining stores all entries hashing to the same bucket in a "
           "secondary structure. The probing methods instead search for another slot."),
        _q("Q2006", "CS301", "Advanced Data Structures", "Dynamic Programming", "Intermediate", 5,
           "Which two properties must a problem have to be solvable by dynamic programming?",
           ["Optimal substructure and overlapping subproblems",
            "Greedy choice and optimal substructure",
            "Divide and conquer with independent subproblems",
            "Monotonicity and convexity"],
           "Optimal substructure and overlapping subproblems",
           "DP applies when an optimal solution is built from optimal sub-solutions "
           "and the same subproblems recur, making memoisation worthwhile."),
        _q("Q2007", "CS301", "Advanced Data Structures", "Dynamic Programming", "Advanced", 10,
           "What distinguishes memoisation from tabulation?",
           ["Memoisation is top-down and lazy; tabulation is bottom-up and eager",
            "Memoisation is bottom-up; tabulation is top-down",
            "Memoisation uses less memory in every case",
            "Tabulation cannot solve overlapping subproblems"],
           "Memoisation is top-down and lazy; tabulation is bottom-up and eager",
           "Memoisation recurses and caches results as needed. Tabulation iterates "
           "from the base cases upward, computing every entry."),

        # â”€â”€ SE3040 Software Engineering â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _q("Q3001", "SE3040", "Software Engineering", "Design Patterns", "Beginner", 2,
           "Which pattern ensures a class has only one instance?",
           ["Singleton", "Factory", "Observer", "Decorator"], "Singleton",
           "Singleton restricts a class to one instance and exposes a single global "
           "access point to it."),
        _q("Q3002", "SE3040", "Software Engineering", "Design Patterns", "Intermediate", 5,
           "Which pattern defines a one-to-many dependency so dependents are notified of state changes?",
           ["Observer", "Adapter", "Builder", "Strategy"], "Observer",
           "Observer is a behavioural pattern: subjects notify registered observers "
           "automatically whenever their state changes."),
        _q("Q3003", "SE3040", "Software Engineering", "Design Patterns", "Advanced", 10,
           "Which pattern adds responsibilities to an object dynamically without subclassing?",
           ["Decorator", "Facade", "Proxy", "Composite"], "Decorator",
           "Decorator wraps an object in another with the same interface, layering "
           "behaviour at runtime rather than through inheritance."),
        _q("Q3004", "SE3040", "Software Engineering", "Testing", "Intermediate", 5,
           "In test-driven development, what is the correct order of steps?",
           ["Write a failing test, make it pass, then refactor",
            "Write the code, then write tests to match",
            "Write all tests, then all code, then refactor",
            "Refactor, write a test, then write the code"],
           "Write a failing test, make it pass, then refactor",
           "TDD follows red-green-refactor: a failing test first, the simplest code "
           "that passes it, then cleanup with the test as a safety net."),
        _q("Q3005", "SE3040", "Software Engineering", "Agile", "Beginner", 2,
           "What is the purpose of a sprint retrospective?",
           ["To inspect the team's process and identify improvements",
            "To demonstrate completed work to stakeholders",
            "To estimate the next sprint's backlog items",
            "To assign individual performance ratings"],
           "To inspect the team's process and identify improvements",
           "The retrospective examines how the team worked and agrees improvements. "
           "Demonstrating work to stakeholders is the sprint review."),
    ]
    return _insert_missing(db, QuestionDB, questions)


def _seed_exams(db: Session) -> int:
    exams = [
        ExamDB(
            id="exam-001",
            module_id="cs303",
            module_code="CS303",
            module_name="Database Systems",
            name="Adaptive Database Systems Assessment",
            questions_count=8,
            duration="45 mins",
            total_marks=44,
            passing_marks=50,
            students_assigned=2,
            status="Active",
            published_date="2026-07-10",
            is_adaptive=True,
            min_questions=5,
            max_questions=8,
            target_precision=0.35,
            created_by="lec-001",
        ),
        ExamDB(
            id="exam-002",
            module_id="cs301",
            module_code="CS301",
            module_name="Advanced Data Structures",
            name="Data Structures Adaptive Midterm",
            questions_count=7,
            duration="60 mins",
            total_marks=39,
            passing_marks=45,
            students_assigned=2,
            status="Active",
            published_date="2026-07-18",
            is_adaptive=True,
            min_questions=5,
            max_questions=7,
            target_precision=0.35,
            created_by="lec-003",
        ),
        ExamDB(
            id="exam-003",
            module_id="se3040",
            module_code="SE3040",
            module_name="Software Engineering",
            name="Design Patterns and Practice Quiz",
            questions_count=5,
            duration="30 mins",
            total_marks=24,
            passing_marks=50,
            students_assigned=2,
            status="Active",
            published_date="2026-07-22",
            is_adaptive=True,
            min_questions=4,
            max_questions=5,
            target_precision=0.40,
            created_by="lec-001",
        ),
    ]
    return _insert_missing(db, ExamDB, exams)


def _seed_assignments(db: Session) -> int:
    """Assign every seeded exam to every seeded student."""
    if db.query(ExamAssignmentDB).count() > 0:
        return 0

    students = db.query(UserDB).filter(UserDB.role == "Student").all()
    exams = db.query(ExamDB).all()

    created = 0
    for exam in exams:
        for student in students:
            db.add(
                ExamAssignmentDB(
                    id=f"asn-{uuid.uuid4().hex[:10]}",
                    exam_id=exam.id,
                    student_id=student.id,
                    assigned_at=timestamp_str(),
                    status="Assigned",
                )
            )
            created += 1
    db.flush()
    return created


def seed_initial_data(db: Session) -> Optional[Dict[str, Any]]:
    """Seed demo content and build the RAG corpus. Returns a summary, or ``None``."""
    summary: Dict[str, Any] = {}

    counts = {
        "users": _seed_users(db),
        "modules": _seed_modules(db),
        "materials": _seed_materials(db),
        "questions": _seed_questions(db),
        "exams": _seed_exams(db),
        "assignments": _seed_assignments(db),
    }
    db.commit()

    summary = {key: value for key, value in counts.items() if value}

    # Build the corpus whenever content was seeded, or whenever it is empty â€”
    # the retrieval engine is useless without it, and an empty corpus is the one
    # failure mode a demo would not otherwise reveal.
    from ai.rag.ingest import corpus_stats
    from models.domain import KnowledgeChunkDB

    corpus_empty = db.query(KnowledgeChunkDB).count() == 0
    stats = corpus_stats(db)

    # Vectors produced by a different embedding model are not comparable, so the
    # retriever deliberately skips them â€” which would silently degrade retrieval
    # to lexical-only after switching backends (e.g. installing
    # sentence-transformers, flipping RAG_EMBEDDING_BACKEND, or changing the
    # model name). Detect that and re-embed rather than leaving it as a manual
    # step nobody knows to run.
    stale = bool(stats.get("needsRebuild"))
    if stale:
        logger.warning(
            "Corpus holds %d chunk(s) embedded with a different model than the "
            "active encoder (%s) â€” rebuilding so dense retrieval stays usable.",
            stats.get("staleChunks", 0),
            stats.get("activeEncoder", {}).get("model"),
        )

    if summary.get("materials") or summary.get("questions") or corpus_empty or stale:
        report = ingest_all(db, rebuild=stale)
        summary["corpusChunks"] = report.chunks_created
        summary["embeddingModel"] = report.embedding_model
        if stale:
            summary["corpusRebuilt"] = True
        if report.errors:
            summary["corpusErrors"] = report.errors

    return summary or None

