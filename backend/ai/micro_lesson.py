def generate_micro_lesson(topic: str, score: float) -> dict:
    """Generate a micro-lesson based on the topic and score."""
    topic_lower = topic.lower()
    
    lessons = {
        "normalization": {
            "title": "Understanding Database Normalization",
            "content": "Normalization is the process of organizing data in a database. This includes creating tables and establishing relationships between those tables according to rules designed both to protect the data and to make the database more flexible by eliminating redundancy and inconsistent dependency.",
            "key_points": [
                "1NF: Eliminate repeating groups.",
                "2NF: Eliminate redundant data (partial dependencies).",
                "3NF: Eliminate columns not dependent on key (transitive dependencies)."
            ],
            "practice_questions": [
                "What is the main goal of 3NF?",
                "How does 1NF differ from 2NF?"
            ]
        },
        "sql": {
            "title": "Mastering SQL Queries",
            "content": "SQL (Structured Query Language) is used to communicate with a database. It is the standard language for relational database management systems. SQL statements are used to perform tasks such as update data on a database, or retrieve data from a database.",
            "key_points": [
                "SELECT statements are used to query data.",
                "JOINs combine rows from two or more tables.",
                "WHERE clauses filter records."
            ],
            "practice_questions": [
                "What is the difference between INNER JOIN and LEFT JOIN?",
                "How do you filter results using a WHERE clause?"
            ]
        },
        "graph traversal": {
            "title": "Graph Traversal Algorithms: BFS & DFS",
            "content": "Graph traversal is the process of visiting all nodes in a graph. The two most common algorithms are Breadth-First Search (BFS) and Depth-First Search (DFS). BFS explores neighbor nodes first, while DFS explores as far as possible along each branch before backtracking.",
            "key_points": [
                "BFS uses a Queue data structure.",
                "DFS uses a Stack data structure (or recursion).",
                "BFS is optimal for finding the shortest path in unweighted graphs."
            ],
            "practice_questions": [
                "Which data structure is used in BFS?",
                "When would you prefer DFS over BFS?"
            ]
        },
        "dynamic programming": {
            "title": "Introduction to Dynamic Programming",
            "content": "Dynamic Programming is a method for solving complex problems by breaking them down into simpler subproblems. It is applicable when the subproblems overlap, meaning that the same subproblem is solved multiple times. By storing the results of these subproblems (memoization), we save computation time.",
            "key_points": [
                "Requires optimal substructure and overlapping subproblems.",
                "Memoization (top-down) caches results.",
                "Tabulation (bottom-up) builds solutions iteratively."
            ],
            "practice_questions": [
                "What are the two key properties required for DP?",
                "Explain the difference between memoization and tabulation."
            ]
        },
        "design patterns": {
            "title": "Software Design Patterns",
            "content": "Design patterns are typical solutions to commonly occurring problems in software design. They are like pre-made blueprints that you can customize to solve a recurring design problem in your code.",
            "key_points": [
                "Creational patterns deal with object creation (e.g., Singleton).",
                "Structural patterns deal with object composition (e.g., Decorator).",
                "Behavioral patterns deal with communication between objects (e.g., Observer)."
            ],
            "practice_questions": [
                "What problem does the Singleton pattern solve?",
                "Give an example of a behavioral pattern."
            ]
        },
        "transactions": {
            "title": "Database Transactions and ACID",
            "content": "A transaction is a single unit of work in a database. To ensure data integrity, transactions must follow the ACID properties: Atomicity, Consistency, Isolation, and Durability.",
            "key_points": [
                "Atomicity: All or nothing.",
                "Consistency: Valid state transitions.",
                "Isolation: Concurrent transactions don't interfere.",
                "Durability: Committed data is saved permanently."
            ],
            "practice_questions": [
                "What does ACID stand for?",
                "Why is Isolation important in databases?"
            ]
        },
        "data structures": {
            "title": "Core Data Structures",
            "content": "Data structures provide a way to organize and store data efficiently. Choosing the right data structure can drastically improve the performance of your algorithm.",
            "key_points": [
                "Arrays offer O(1) access but O(n) insertion/deletion.",
                "Linked Lists offer O(1) insertion/deletion but O(n) access.",
                "Hash Tables offer average O(1) for access, insertion, and deletion."
            ],
            "practice_questions": [
                "What is the time complexity of accessing an element in an array?",
                "How does a Hash Table resolve collisions?"
            ]
        }
    }
    
    # Generic fallback
    generic = {
        "title": f"Reviewing {topic.title()}",
        "content": f"It looks like you need a quick review of {topic}. Make sure to go over the fundamental concepts, understand the core definitions, and practice applying them to different problems.",
        "key_points": [
            f"Review the definition of {topic}.",
            "Understand its main applications.",
            "Practice related exercises."
        ],
        "practice_questions": [
            f"What is the core concept behind {topic}?",
            f"Can you give a real-world example of {topic}?"
        ]
    }
    
    # If score is very low, we could adjust tone, but we keep it simple here.
    return lessons.get(topic_lower, generic)
