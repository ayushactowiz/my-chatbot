from flask import Flask, render_template, request, jsonify
from openai import OpenAI
import sqlite3
import os
import json
import pandas as pd
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB max upload

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'chatbot.db')
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {'.csv', '.xlsx', '.xls', '.json', '.parquet'}
SAMPLE_ROWS = 20  # Number of sample rows to include in file summary

# Initialize the OpenRouter client
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key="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"
)

SYSTEM_PROMPT = """You are Nemotron, a helpful, knowledgeable, and friendly AI assistant. 
You provide clear, accurate, and well-structured responses. When appropriate, use markdown 
formatting for code blocks, lists, and emphasis. You maintain context from the conversation 
history and refer back to earlier topics when relevant."""


# ==================== Database Functions ====================

def get_db():
    """Get a database connection."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize the database tables."""
    conn = get_db()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT 'New Chat',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (conversation_id) REFERENCES conversations (id)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            file_type TEXT NOT NULL,
            file_path TEXT NOT NULL,
            summary TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (conversation_id) REFERENCES conversations (id)
        )
    ''')
    conn.commit()
    conn.close()


def create_conversation(title="New Chat"):
    """Create a new conversation and return its ID."""
    conn = get_db()
    cursor = conn.execute(
        "INSERT INTO conversations (title) VALUES (?)", (title,)
    )
    conn.commit()
    conv_id = cursor.lastrowid
    conn.close()
    return conv_id


def get_conversations():
    """Get all conversations ordered by most recent."""
    conn = get_db()
    rows = conn.execute(
        "SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_conversation(conv_id):
    """Get a single conversation."""
    conn = get_db()
    row = conn.execute(
        "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
        (conv_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def update_conversation_title(conv_id, title):
    """Update a conversation's title."""
    conn = get_db()
    conn.execute(
        "UPDATE conversations SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (title, conv_id)
    )
    conn.commit()
    conn.close()


def touch_conversation(conv_id):
    """Update the conversation's updated_at timestamp."""
    conn = get_db()
    conn.execute(
        "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (conv_id,)
    )
    conn.commit()
    conn.close()


def delete_conversation(conv_id):
    """Delete a conversation and all its messages and files."""
    conn = get_db()
    # Get file paths to delete
    files = conn.execute(
        "SELECT file_path FROM files WHERE conversation_id = ?", (conv_id,)
    ).fetchall()
    for f in files:
        try:
            if os.path.exists(f['file_path']):
                os.remove(f['file_path'])
        except Exception:
            pass

    conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
    conn.execute("DELETE FROM files WHERE conversation_id = ?", (conv_id,))
    conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
    conn.commit()
    conn.close()


def add_message(conv_id, role, content):
    """Add a message to a conversation."""
    conn = get_db()
    conn.execute(
        "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
        (conv_id, role, content)
    )
    conn.execute(
        "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (conv_id,)
    )
    conn.commit()
    conn.close()


def get_messages(conv_id):
    """Get all messages for a conversation."""
    conn = get_db()
    rows = conn.execute(
        "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id",
        (conv_id,)
    ).fetchall()
    conn.close()
    return [{"role": row["role"], "content": row["content"]} for row in rows]


def get_file_context(conv_id):
    """Get the file summary context for a conversation."""
    conn = get_db()
    rows = conn.execute(
        "SELECT filename, summary FROM files WHERE conversation_id = ?",
        (conv_id,)
    ).fetchall()
    conn.close()

    if not rows:
        return None

    context_parts = []
    for row in rows:
        context_parts.append(
            f"### Uploaded File: {row['filename']}\n\n{row['summary']}"
        )

    return "\n\n".join(context_parts)


# ==================== File Parsing Functions ====================

def parse_file(file_path, extension):
    """Parse an uploaded file into a DataFrame."""
    if extension == '.csv':
        return pd.read_csv(file_path)
    elif extension in ('.xlsx', '.xls'):
        return pd.read_excel(file_path)
    elif extension == '.json':
        try:
            return pd.read_json(file_path)
        except ValueError:
            # Try to normalize nested JSON
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list):
                return pd.json_normalize(data)
            elif isinstance(data, dict):
                # Check if it's a dict of lists
                return pd.DataFrame(data)
            else:
                raise ValueError("Unsupported JSON structure")
    elif extension == '.parquet':
        return pd.read_parquet(file_path)
    else:
        raise ValueError(f"Unsupported file type: {extension}")


def generate_file_summary(df, filename):
    """Generate a text summary of a DataFrame for AI context."""
    lines = []
    lines.append(f"File: {filename}")
    lines.append(f"Contains {len(df)} rows and {len(df.columns)} columns.")
    lines.append(f"Columns: {', '.join(df.columns.astype(str))}")
    lines.append(f"Data types: {dict(df.dtypes.astype(str))}")

    # Basic stats for numeric columns
    numeric_cols = df.select_dtypes(include=['number']).columns
    if len(numeric_cols) > 0:
        lines.append("\nNumeric column statistics:")
        stats = df[numeric_cols].describe().to_string()
        lines.append(stats)

    # Categorical columns - show unique values
    cat_cols = df.select_dtypes(include=['object', 'category']).columns
    for col in cat_cols[:5]:  # Limit to first 5 categorical columns
        unique_count = df[col].nunique()
        if unique_count <= 20:
            values = df[col].dropna().unique()[:10]
            lines.append(f"\nColumn '{col}' unique values ({unique_count}): {list(values)}")
        else:
            lines.append(f"\nColumn '{col}' has {unique_count} unique values")

    # Sample data
    sample_count = min(SAMPLE_ROWS, len(df))
    if sample_count > 0:
        lines.append(f"\nSample data (first {sample_count} rows):")
        sample = df.head(sample_count).to_string()
        lines.append(sample)

    return "\n".join(lines)


# ==================== AI Functions ====================

def ask_nemotron(conv_id, model="nvidia/nemotron-3-super-120b-a12b:free"):
    """
    Send the conversation to the Nemotron model via OpenRouter.

    Args:
        conv_id (int): The conversation ID.
        model (str): The model identifier to use.

    Returns:
        str: The model's response content.
    """
    # Build messages with system prompt
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # Add file context if a file is uploaded for this conversation
    file_context = get_file_context(conv_id)
    if file_context:
        messages.append({
            "role": "system",
            "content": (
                "The user has uploaded the following file(s). Use this data to answer "
                "questions about the file accurately. If the user asks about the file, "
                "refer to this data.\n\n" + file_context
            )
        })

    # Add conversation history
    history = get_messages(conv_id)
    messages.extend(history)

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=0.7,
        top_p=0.95,
        max_tokens=16384
    )

    return response.choices[0].message.content


# ==================== Routes ====================

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/conversations", methods=["GET"])
def list_conversations():
    """List all conversations."""
    conversations = get_conversations()
    return jsonify({"conversations": conversations})


@app.route("/conversations", methods=["POST"])
def new_conversation():
    """Create a new conversation."""
    conv_id = create_conversation()
    return jsonify({"id": conv_id, "title": "New Chat"})


@app.route("/conversations/<int:conv_id>", methods=["GET"])
def get_conversation_messages(conv_id):
    """Get messages for a specific conversation."""
    conversation = get_conversation(conv_id)
    if not conversation:
        return jsonify({"error": "Conversation not found"}), 404

    messages = get_messages(conv_id)

    # Get file info
    conn = get_db()
    files = conn.execute(
        "SELECT id, filename, file_type FROM files WHERE conversation_id = ?",
        (conv_id,)
    ).fetchall()
    conn.close()

    return jsonify({
        "conversation": conversation,
        "messages": messages,
        "files": [dict(f) for f in files]
    })


@app.route("/conversations/<int:conv_id>", methods=["DELETE"])
def delete_conv(conv_id):
    """Delete a conversation."""
    delete_conversation(conv_id)
    return jsonify({"status": "success"})


@app.route("/conversations/<int:conv_id>/rename", methods=["POST"])
def rename_conv(conv_id):
    """Rename a conversation."""
    data = request.get_json()
    new_title = data.get("title", "").strip()

    if not new_title:
        return jsonify({"error": "Title is required"}), 400

    conversation = get_conversation(conv_id)
    if not conversation:
        return jsonify({"error": "Conversation not found"}), 404

    update_conversation_title(conv_id, new_title)
    return jsonify({"status": "success", "id": conv_id, "title": new_title})


@app.route("/upload", methods=["POST"])
def upload_file():
    """Upload and parse a file for a conversation."""
    if 'file' not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No file selected"}), 400

    conv_id = request.form.get('conversation_id', type=int)
    if not conv_id:
        return jsonify({"error": "Conversation ID is required"}), 400

    # Validate extension
    filename = secure_filename(file.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({
            "error": f"Unsupported file type: {ext}. Supported types: CSV, Excel, JSON, Parquet"
        }), 400

    # Save file
    file_path = os.path.join(UPLOAD_FOLDER, f"{conv_id}_{filename}")
    file.save(file_path)

    try:
        # Parse the file
        df = parse_file(file_path, ext)

        # Generate summary
        summary = generate_file_summary(df, filename)

        # Store file info in database
        conn = get_db()
        conn.execute(
            "INSERT INTO files (conversation_id, filename, file_type, file_path, summary) VALUES (?, ?, ?, ?, ?)",
            (conv_id, filename, ext, file_path, summary)
        )
        conn.commit()
        conn.close()

        # Add a system message about the file upload
        add_message(
            conv_id, "system",
            f"📁 File '{filename}' uploaded successfully. "
            f"Contains {len(df)} rows and {len(df.columns)} columns. "
            f"You can now ask questions about this file."
        )

        return jsonify({
            "status": "success",
            "filename": filename,
            "rows": len(df),
            "columns": len(df.columns),
            "message": f"File '{filename}' uploaded successfully!"
        })

    except Exception as e:
        # Clean up file if parsing failed
        if os.path.exists(file_path):
            os.remove(file_path)
        return jsonify({"error": f"Failed to parse file: {str(e)}"}), 400


@app.route("/chat", methods=["POST"])
def chat():
    """Send a message in a conversation."""
    data = request.get_json()
    question = data.get("message", "")
    conv_id = data.get("conversation_id")

    if not question:
        return jsonify({"error": "Message is required"}), 400

    # Create conversation if not provided
    if not conv_id:
        conv_id = create_conversation()

    # Update conversation title with first message if it's still "New Chat"
    conversation = get_conversation(conv_id)
    if conversation and conversation["title"] == "New Chat":
        title = question[:50] + ("..." if len(question) > 50 else "")
        update_conversation_title(conv_id, title)

    try:
        # Add user message to history
        add_message(conv_id, "user", question)

        # Get response from the model
        answer = ask_nemotron(conv_id)

        # Add assistant response to history
        add_message(conv_id, "assistant", answer)

        return jsonify({"response": answer, "conversation_id": conv_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/clear", methods=["POST"])
def clear():
    """Clear the current conversation's messages."""
    data = request.get_json()
    conv_id = data.get("conversation_id")

    if not conv_id:
        return jsonify({"error": "Conversation ID is required"}), 400

    conn = get_db()
    conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
    conn.execute(
        "UPDATE conversations SET title = 'New Chat', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (conv_id,)
    )
    conn.commit()
    conn.close()

    return jsonify({"status": "success"})


# Initialize database on startup
init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5000)