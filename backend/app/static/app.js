document.addEventListener("DOMContentLoaded", () => {
    const chatForm = document.getElementById("chatForm");
    const userInput = document.getElementById("userInput");
    const chatHistory = document.getElementById("chatHistory");
    const sendBtn = document.getElementById("sendBtn");

    // Maintain a lightweight session ID per tab/session
    let sessionId = sessionStorage.getItem("pilgrim_session_id");
    if (!sessionId) {
        sessionId = "sess_" + Date.now() + "_" + Math.random().toString(36).substring(2, 9);
        sessionStorage.setItem("pilgrim_session_id", sessionId);
    }

    chatForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const question = userInput.value.trim();
        if (!question) return;

        // Append User Message
        appendMessage("user", question);
        userInput.value = "";
        sendBtn.disabled = true;

        // Show Typing Indicator
        const loadingId = appendLoadingBubble();

        try {
            const response = await fetch("/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question, session_id: sessionId })
            });


            removeLoadingBubble(loadingId);

            if (!response.ok) {
                const errData = await response.json().catch(() => ({}));
                appendMessage("bot", `⚠️ Error: ${errData.detail || "Server error"}`);
                return;
            }

            const data = await response.json();
            appendBotResponse(data);

        } catch (err) {
            removeLoadingBubble(loadingId);
            appendMessage("bot", `⚠️ Connection error. Please ensure local RAG API server is running on port 8000.`);
        } finally {
            sendBtn.disabled = false;
            scrollToBottom();
        }
    });

    window.sendSample = function(queryText) {
        userInput.value = queryText;
        chatForm.dispatchEvent(new Event("submit"));
    };

    function appendMessage(sender, text) {
        const msgDiv = document.createElement("div");
        msgDiv.className = `message ${sender}`;

        const avatar = document.createElement("div");
        avatar.className = "avatar";
        avatar.innerHTML = sender === "user" 
            ? `<i data-lucide="user"></i>` 
            : `<i data-lucide="sparkles"></i>`;

        const bubble = document.createElement("div");
        bubble.className = "bubble";
        bubble.innerText = text;

        msgDiv.appendChild(avatar);
        msgDiv.appendChild(bubble);

        chatHistory.appendChild(msgDiv);
        lucide.createIcons();
        scrollToBottom();
    }

    function appendBotResponse(data) {
        const msgDiv = document.createElement("div");
        msgDiv.className = "message bot";

        const avatar = document.createElement("div");
        avatar.className = "avatar";
        avatar.innerHTML = `<i data-lucide="sparkles"></i>`;

        const bubble = document.createElement("div");
        bubble.className = "bubble";

        // Format Answer text with linebreaks
        const textPara = document.createElement("p");
        textPara.innerHTML = data.answer.replace(/\n/g, "<br>");
        bubble.appendChild(textPara);

        // Sources & Metadata section
        if (data.sources && data.sources.length > 0) {
            const metaDiv = document.createElement("div");
            metaDiv.className = "meta-info";
            
            metaDiv.innerHTML = `<span><i data-lucide="file-text"></i> Sources:</span>`;
            data.sources.forEach(src => {
                const tag = document.createElement("span");
                tag.className = "source-tag";
                tag.innerText = src;
                metaDiv.appendChild(tag);
            });

            if (data.confidence_score !== undefined && data.confidence_score > -900) {
                const conf = document.createElement("span");
                conf.className = "confidence-tag";
                conf.innerText = `Confidence: ${data.confidence_score.toFixed(2)}`;
                metaDiv.appendChild(conf);
            }

            bubble.appendChild(metaDiv);
        }

        msgDiv.appendChild(avatar);
        msgDiv.appendChild(bubble);

        chatHistory.appendChild(msgDiv);
        lucide.createIcons();
        scrollToBottom();
    }

    function appendLoadingBubble() {
        const id = "loading_" + Date.now();
        const msgDiv = document.createElement("div");
        msgDiv.className = "message bot";
        msgDiv.id = id;

        const avatar = document.createElement("div");
        avatar.className = "avatar";
        avatar.innerHTML = `<i data-lucide="sparkles"></i>`;

        const bubble = document.createElement("div");
        bubble.className = "bubble";
        bubble.innerHTML = `<em>Thinking... searching Qdrant & BM25 local index...</em>`;

        msgDiv.appendChild(avatar);
        msgDiv.appendChild(bubble);

        chatHistory.appendChild(msgDiv);
        lucide.createIcons();
        scrollToBottom();
        return id;
    }

    function removeLoadingBubble(id) {
        const elem = document.getElementById(id);
        if (elem) elem.remove();
    }

    function scrollToBottom() {
        chatHistory.scrollTop = chatHistory.scrollHeight;
    }
});
