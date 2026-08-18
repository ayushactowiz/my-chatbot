const chatMessages = document.getElementById('chatMessages');
const userInput = document.getElementById('userInput');
const sendBtn = document.getElementById('sendBtn');
const clearBtn = document.getElementById('clearChat');
const newChatBtn = document.getElementById('newChatBtn');
const conversationList = document.getElementById('conversationList');
const uploadBtn = document.getElementById('uploadBtn');
const fileInput = document.getElementById('fileInput');
const uploadModal = document.getElementById('uploadModal');
const modalClose = document.getElementById('modalClose');
const dropZone = document.getElementById('dropZone');
const browseBtn = document.getElementById('browseBtn');
const uploadStatus = document.getElementById('uploadStatus');
const chatTitle = document.getElementById('chatTitle');
const renameModal = document.getElementById('renameModal');
const renameInput = document.getElementById('renameInput');
const renameModalClose = document.getElementById('renameModalClose');
const renameCancelBtn = document.getElementById('renameCancelBtn');
const renameSaveBtn = document.getElementById('renameSaveBtn');

// Current conversation state
let currentConversationId = null;
let isSending = false;
let renamingConversationId = null;

// Configure marked for safe rendering
marked.setOptions({
    breaks: true,
    gfm: true
});

// ==================== Initialization ====================

// Load conversations on page load
loadConversations();
createNewConversation();

// ==================== Conversation Management ====================

function loadConversations() {
    fetch('/conversations')
        .then(response => response.json())
        .then(data => {
            renderConversationList(data.conversations);
        })
        .catch(error => {
            console.error('Error loading conversations:', error);
        });
}

function renderConversationList(conversations) {
    conversationList.innerHTML = '';
    conversations.forEach(conv => {
        const item = document.createElement('div');
        item.className = 'conversation-item' + (conv.id === currentConversationId ? ' active' : '');
        item.dataset.id = conv.id;

        // Truncate title
        const title = conv.title.length > 30 ? conv.title.substring(0, 30) + '...' : conv.title;

        item.innerHTML = `
            <span class="conv-title">${escapeHtml(title)}</span>
            <span class="conv-actions">
                <span class="conv-rename" title="Rename chat">✏️</span>
                <span class="conv-delete" title="Delete chat">✕</span>
            </span>
        `;

        // Click to open conversation
        item.addEventListener('click', function(e) {
            if (e.target.classList.contains('conv-delete')) {
                e.stopPropagation();
                deleteConversation(conv.id);
                return;
            }
            if (e.target.classList.contains('conv-rename')) {
                e.stopPropagation();
                openRenameModal(conv.id, conv.title);
                return;
            }
            openConversation(conv.id);
        });

        conversationList.appendChild(item);
    });
}

function createNewConversation() {
    fetch('/conversations', {
        method: 'POST'
    })
    .then(response => response.json())
    .then(data => {
        currentConversationId = data.id;
        chatTitle.textContent = 'New Chat';
        chatMessages.innerHTML = '';
        addBotMessage("Hello! I'm Nemotron, your AI assistant. How can I help you today?");
        loadConversations();
    })
    .catch(error => {
        console.error('Error creating conversation:', error);
    });
}

function openConversation(convId) {
    fetch(`/conversations/${convId}`)
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                console.error(data.error);
                return;
            }

            currentConversationId = convId;
            chatTitle.textContent = data.conversation.title;
            chatMessages.innerHTML = '';

            data.messages.forEach(msg => {
                if (msg.role === 'user') {
                    addUserMessage(msg.content);
                } else if (msg.role === 'assistant') {
                    addBotMessage(msg.content);
                } else if (msg.role === 'system') {
                    // Show system messages as info
                    addSystemMessage(msg.content);
                }
            });

            if (data.messages.length === 0) {
                addBotMessage("This conversation is empty. Ask me anything!");
            }

            loadConversations();
        })
        .catch(error => {
            console.error('Error opening conversation:', error);
        });
}

function deleteConversation(convId) {
    if (!confirm('Delete this chat?')) return;

    fetch(`/conversations/${convId}`, {
        method: 'DELETE'
    })
    .then(response => response.json())
    .then(() => {
        if (currentConversationId === convId) {
            createNewConversation();
        } else {
            loadConversations();
        }
    })
    .catch(error => {
        console.error('Error deleting conversation:', error);
    });
}

// ==================== Event Listeners ====================

// Auto-resize textarea
userInput.addEventListener('input', function() {
    this.style.height = 'auto';
    this.style.height = Math.min(this.scrollHeight, 120) + 'px';
});

// Send message on button click
sendBtn.addEventListener('click', sendMessage);

// Send message on Enter key (Shift+Enter for new line)
userInput.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});

// New chat button
newChatBtn.addEventListener('click', createNewConversation);

// Clear chat
clearBtn.addEventListener('click', function() {
    if (!currentConversationId) return;

    fetch('/clear', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({ conversation_id: currentConversationId })
    })
    .then(response => response.json())
    .then(() => {
        chatMessages.innerHTML = '';
        chatTitle.textContent = 'New Chat';
        addBotMessage("Chat cleared! How can I help you?");
        loadConversations();
    })
    .catch(error => {
        console.error('Error clearing chat:', error);
    });
});

// ==================== Rename Conversation ====================

function openRenameModal(convId, currentTitle) {
    renamingConversationId = convId;
    renameInput.value = currentTitle === 'New Chat' ? '' : currentTitle;
    renameModal.style.display = 'flex';
    renameInput.focus();
    renameInput.select();
}

function closeRenameModal() {
    renameModal.style.display = 'none';
    renamingConversationId = null;
    renameInput.value = '';
}

function saveRename() {
    const newTitle = renameInput.value.trim();
    if (!newTitle || !renamingConversationId) return;

    fetch(`/conversations/${renamingConversationId}/rename`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({ title: newTitle })
    })
    .then(response => response.json())
    .then(data => {
        if (data.error) {
            alert(data.error);
            return;
        }
        // Update chat title if this is the current conversation
        if (currentConversationId === renamingConversationId) {
            chatTitle.textContent = newTitle;
        }
        closeRenameModal();
        loadConversations();
    })
    .catch(error => {
        console.error('Error renaming conversation:', error);
        alert('Failed to rename chat. Please try again.');
    });
}

// Rename modal event listeners
renameModalClose.addEventListener('click', closeRenameModal);
renameCancelBtn.addEventListener('click', closeRenameModal);
renameSaveBtn.addEventListener('click', saveRename);

// Close modal on outside click
renameModal.addEventListener('click', function(e) {
    if (e.target === renameModal) {
        closeRenameModal();
    }
});

// Enter key to save, Escape to cancel
renameInput.addEventListener('keydown', function(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        saveRename();
    } else if (e.key === 'Escape') {
        closeRenameModal();
    }
});

// ==================== File Upload ====================

// Open upload modal
uploadBtn.addEventListener('click', function() {
    openUploadModal();
});

// Close modal
modalClose.addEventListener('click', function() {
    closeUploadModal();
});

// Click outside modal to close
uploadModal.addEventListener('click', function(e) {
    if (e.target === uploadModal) {
        closeUploadModal();
    }
});

// Browse files button
browseBtn.addEventListener('click', function() {
    fileInput.click();
});

// File input change
fileInput.addEventListener('change', function() {
    if (this.files.length > 0) {
        uploadFile(this.files[0]);
    }
});

// Drag and drop
dropZone.addEventListener('dragover', function(e) {
    e.preventDefault();
    this.classList.add('dragover');
});

dropZone.addEventListener('dragleave', function() {
    this.classList.remove('dragover');
});

dropZone.addEventListener('drop', function(e) {
    e.preventDefault();
    this.classList.remove('dragover');
    if (e.dataTransfer.files.length > 0) {
        uploadFile(e.dataTransfer.files[0]);
    }
});

function openUploadModal() {
    if (!currentConversationId) {
        createNewConversation();
    }
    uploadModal.style.display = 'flex';
    uploadStatus.innerHTML = '';
    dropZone.style.display = 'block';
}

function closeUploadModal() {
    uploadModal.style.display = 'none';
    fileInput.value = '';
}

function uploadFile(file) {
    // Show status
    dropZone.style.display = 'none';
    uploadStatus.innerHTML = `<div class="uploading">Uploading <strong>${escapeHtml(file.name)}</strong>...</div>`;

    const formData = new FormData();
    formData.append('file', file);
    formData.append('conversation_id', currentConversationId);

    fetch('/upload', {
        method: 'POST',
        body: formData
    })
    .then(response => response.json())
    .then(data => {
        if (data.error) {
            uploadStatus.innerHTML = `<div class="upload-error">❌ ${escapeHtml(data.error)}</div>`;
            setTimeout(() => {
                dropZone.style.display = 'block';
                uploadStatus.innerHTML = '';
            }, 3000);
            return;
        }

        uploadStatus.innerHTML = `<div class="upload-success">
            ✅ ${escapeHtml(data.message)}
            <br><small>${data.rows} rows × ${data.columns} columns</small>
        </div>`;

        // Add bot message about the upload
        addBotMessage(`📁 **${escapeHtml(data.filename)}** uploaded successfully!\n\nContains **${data.rows} rows** and **${data.columns} columns**. You can now ask me questions about this file. Ask about the data, filters, trends, or any insights you need!`);

        // Close modal after delay
        setTimeout(() => {
            closeUploadModal();
        }, 2000);
    })
    .catch(error => {
        console.error('Error uploading file:', error);
        uploadStatus.innerHTML = `<div class="upload-error">❌ Failed to upload file. Please try again.</div>`;
        setTimeout(() => {
            dropZone.style.display = 'block';
            uploadStatus.innerHTML = '';
        }, 3000);
    });
}

// ==================== Chat Functions ====================

function sendMessage() {
    const message = userInput.value.trim();
    if (!message || isSending) return;

    // Create conversation if needed
    if (!currentConversationId) {
        createNewConversation();
        // Wait a moment for conversation creation then send
        setTimeout(() => sendMessageAfterReady(message), 300);
        return;
    }

    sendMessageAfterReady(message);
}

function sendMessageAfterReady(message) {
    isSending = true;

    // Add user message to chat
    addUserMessage(message);
    userInput.value = '';
    userInput.style.height = 'auto';

    // Show typing indicator
    const typingIndicator = addTypingIndicator();

    // Disable input while waiting for response
    sendBtn.disabled = true;
    userInput.disabled = true;

    // Send request to backend
    fetch('/chat', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            message: message,
            conversation_id: currentConversationId
        })
    })
    .then(response => response.json())
    .then(data => {
        // Remove typing indicator
        typingIndicator.remove();

        if (data.response) {
            addBotMessage(data.response);
            // Update conversation ID if it was created
            if (data.conversation_id && data.conversation_id !== currentConversationId) {
                currentConversationId = data.conversation_id;
            }
            // Reload conversations to update titles
            loadConversations();
        } else if (data.error) {
            addBotMessage("Error: " + data.error);
        }
    })
    .catch(error => {
        typingIndicator.remove();
        addBotMessage("Sorry, something went wrong. Please try again.");
        console.error('Error:', error);
    })
    .finally(() => {
        isSending = false;
        sendBtn.disabled = false;
        userInput.disabled = false;
        userInput.focus();
    });
}

function addUserMessage(text) {
    const messageDiv = document.createElement('div');
    messageDiv.className = 'message user-message';
    messageDiv.innerHTML = `<div class="message-content">${escapeHtml(text)}</div>`;
    chatMessages.appendChild(messageDiv);
    scrollToBottom();
}

function addBotMessage(text) {
    const messageDiv = document.createElement('div');
    messageDiv.className = 'message bot-message';
    // Render markdown for bot messages
    messageDiv.innerHTML = `<div class="message-content markdown-body">${marked.parse(text)}</div>`;
    chatMessages.appendChild(messageDiv);
    scrollToBottom();
}

function addSystemMessage(text) {
    const messageDiv = document.createElement('div');
    messageDiv.className = 'message system-message';
    messageDiv.innerHTML = `<div class="message-content">${escapeHtml(text)}</div>`;
    chatMessages.appendChild(messageDiv);
    scrollToBottom();
}

function addTypingIndicator() {
    const typingDiv = document.createElement('div');
    typingDiv.className = 'typing-indicator';
    typingDiv.innerHTML = '<span></span><span></span><span></span>';
    chatMessages.appendChild(typingDiv);
    scrollToBottom();
    return typingDiv;
}

function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}