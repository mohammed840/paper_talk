/* PaperTalk — Main Application JS */

// ── State ──
let pdfDoc = null;
let currentPage = 1;
let totalPages = 0;
let scale = 1.5;
let chatId = null;
let isProcessing = false;
let pdfUrl = null;
let currentTextItems = [];
let highlightTimeout = null;

// ── DOM refs ──
const processingOverlay = document.getElementById('processingOverlay');
const processingStatus = document.getElementById('processingStatus');
const errorOverlay = document.getElementById('errorOverlay');
const errorMessage = document.getElementById('errorMessage');
const mainLayout = document.getElementById('mainLayout');
const paperTitle = document.getElementById('paperTitle');
const chatMessages = document.getElementById('chatMessages');
const chatInput = document.getElementById('chatInput');
const sendBtn = document.getElementById('sendBtn');
const pdfCanvas = document.getElementById('pdfCanvas');
const pageInput = document.getElementById('pageInput');
const totalPagesEl = document.getElementById('totalPages');
const prevBtn = document.getElementById('prevBtn');
const nextBtn = document.getElementById('nextBtn');
const zoomLevelEl = document.getElementById('zoomLevel');
const textLayer = document.getElementById('textLayer');
const highlightLayer = document.getElementById('highlightLayer');
const pageWrapper = document.getElementById('pageWrapper');

// ── Init ──
document.addEventListener('DOMContentLoaded', () => {
    pdfjsLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
    startProcessing();
    chatInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });
    pageInput.addEventListener('change', () => {
        const p = parseInt(pageInput.value);
        if (p >= 1 && p <= totalPages) {
            currentPage = p;
            renderPage(currentPage);
        }
    });
});

// ── Processing ──
async function startProcessing() {
    processingOverlay.style.display = 'flex';
    errorOverlay.style.display = 'none';
    mainLayout.style.display = 'none';

    try {
        await fetch(`/api/papers/${PAPER_ID}/process`, { method: 'POST' });
    } catch (e) { /* poll will handle */ }

    pollStatus();
}

async function pollStatus() {
    const maxAttempts = 300;
    let attempts = 0;

    const poll = async () => {
        attempts++;
        try {
            const resp = await fetch(`/api/papers/${PAPER_ID}`);
            const data = await resp.json();

            if (data.status === 'ready') {
                paperTitle.textContent = data.title || 'Paper';
                totalPages = data.total_pages || 0;
                processingOverlay.style.display = 'none';
                mainLayout.style.display = 'flex';

                // Build PDF URL from file_path
                if (data.file_path) {
                    const filename = data.file_path.split('/').pop();
                    pdfUrl = `/storage/pdfs/${filename}`;
                }
                loadPdf();
                return;
            } else if (data.status === 'error') {
                showError(data.error_message || 'Processing failed');
                return;
            } else {
                processingStatus.textContent = `Processing... (${attempts}s)`;
            }
        } catch (e) {
            processingStatus.textContent = 'Connecting...';
        }

        if (attempts < maxAttempts) {
            setTimeout(poll, 1000);
        } else {
            showError('Processing timed out. Please try again.');
        }
    };

    poll();
}

function showError(msg) {
    processingOverlay.style.display = 'none';
    errorOverlay.style.display = 'flex';
    errorMessage.textContent = msg;
}

// ── PDF Rendering with Text Layer ──
async function loadPdf() {
    if (!pdfUrl) {
        console.error('No PDF URL');
        return;
    }
    try {
        const loadingTask = pdfjsLib.getDocument(pdfUrl);
        pdfDoc = await loadingTask.promise;
        totalPages = pdfDoc.numPages;
        totalPagesEl.textContent = totalPages;
        pageInput.max = totalPages;
        console.log('PDF loaded:', totalPages, 'pages');
        renderPage(1);
    } catch (e) {
        console.error('PDF load error:', e);
    }
}

async function renderPage(pageNum, highlightQuote) {
    if (!pdfDoc) return;
    currentPage = pageNum;
    pageInput.value = pageNum;
    prevBtn.disabled = pageNum <= 1;
    nextBtn.disabled = pageNum >= totalPages;

    const page = await pdfDoc.getPage(pageNum);
    const viewport = page.getViewport({ scale });
    const canvas = pdfCanvas;
    const ctx = canvas.getContext('2d');
    canvas.height = viewport.height;
    canvas.width = viewport.width;

    // Size the wrapper to match
    pageWrapper.style.width = viewport.width + 'px';
    pageWrapper.style.height = viewport.height + 'px';

    // Render the canvas
    await page.render({ canvasContext: ctx, viewport }).promise;

    // Build text layer for highlighting
    textLayer.innerHTML = '';
    highlightLayer.innerHTML = '';
    textLayer.style.width = viewport.width + 'px';
    textLayer.style.height = viewport.height + 'px';
    highlightLayer.style.width = viewport.width + 'px';
    highlightLayer.style.height = viewport.height + 'px';

    const textContent = await page.getTextContent();
    currentTextItems = [];

    textContent.items.forEach(item => {
        if (!item.str) return;
        const tx = pdfjsLib.Util.transform(viewport.transform, item.transform);
        const span = document.createElement('span');
        span.textContent = item.str;
        const fontSize = Math.sqrt(tx[0] * tx[0] + tx[1] * tx[1]);
        span.style.position = 'absolute';
        span.style.left = tx[4] + 'px';
        span.style.top = (tx[5] - fontSize) + 'px';
        span.style.fontSize = fontSize + 'px';
        span.style.fontFamily = 'sans-serif';
        span.style.transformOrigin = '0% 0%';
        // Make text invisible but selectable
        span.style.color = 'transparent';
        textLayer.appendChild(span);
        currentTextItems.push({ str: item.str, el: span, x: tx[4], y: tx[5] - fontSize, w: item.width * scale, h: fontSize });
    });

    // If we need to highlight something
    if (highlightQuote) {
        setTimeout(() => highlightText(highlightQuote), 100);
    }
}

// ── Highlight Text on PDF ──
function highlightText(quote) {
    if (!quote || !currentTextItems.length) return;

    // Clear old highlights
    highlightLayer.innerHTML = '';

    // Normalize the quote for fuzzy matching
    const normalizedQuote = quote.toLowerCase().replace(/\s+/g, ' ').trim();
    if (normalizedQuote.length < 5) return;

    // Build full page text with position mapping
    let fullText = '';
    const charMap = []; // maps char index in fullText -> textItem index
    currentTextItems.forEach((item, idx) => {
        for (let i = 0; i < item.str.length; i++) {
            charMap.push(idx);
            fullText += item.str[i];
        }
        charMap.push(idx);
        fullText += ' ';
    });

    const normalizedFull = fullText.toLowerCase().replace(/\s+/g, ' ');

    // Try to find the quote (or a significant substring of it)
    let searchStr = normalizedQuote;
    let matchIdx = -1;

    // Try full quote first, then progressively shorter
    for (let len = searchStr.length; len >= Math.min(20, searchStr.length); len -= 5) {
        const sub = searchStr.substring(0, len);
        matchIdx = normalizedFull.indexOf(sub);
        if (matchIdx >= 0) {
            searchStr = sub;
            break;
        }
    }

    if (matchIdx < 0) return;

    // Map back to original char positions
    let origStart = -1, origEnd = -1;
    let normIdx = 0;
    for (let i = 0; i < fullText.length && normIdx <= matchIdx + searchStr.length; i++) {
        const normChar = fullText[i].toLowerCase().replace(/\s+/g, ' ');
        if (normIdx === matchIdx && origStart < 0) origStart = i;
        if (normIdx === matchIdx + searchStr.length) { origEnd = i; break; }
        normIdx++;
    }
    if (origStart < 0) origStart = 0;
    if (origEnd < 0) origEnd = Math.min(origStart + searchStr.length + 20, fullText.length);

    // Find which text items are in the match range
    const matchedItems = new Set();
    for (let i = origStart; i < origEnd && i < charMap.length; i++) {
        matchedItems.add(charMap[i]);
    }

    // Create highlight rectangles
    matchedItems.forEach(idx => {
        const item = currentTextItems[idx];
        if (!item) return;
        const rect = item.el.getBoundingClientRect();
        const layerRect = highlightLayer.getBoundingClientRect();
        const div = document.createElement('div');
        div.className = 'highlight-rect';
        div.style.left = (rect.left - layerRect.left) + 'px';
        div.style.top = (rect.top - layerRect.top) + 'px';
        div.style.width = rect.width + 'px';
        div.style.height = rect.height + 'px';
        highlightLayer.appendChild(div);
    });

    // Auto-clear highlights after 12 seconds
    if (highlightTimeout) clearTimeout(highlightTimeout);
    highlightTimeout = setTimeout(() => {
        highlightLayer.innerHTML = '';
    }, 12000);
}

function jumpToPage(page, quote) {
    if (page >= 1 && page <= totalPages) {
        renderPage(page, quote);
        // Scroll PDF container to top
        document.getElementById('pdfContainer').scrollTop = 0;
    }
}

function prevPage() { if (currentPage > 1) renderPage(currentPage - 1); }
function nextPage() { if (currentPage < totalPages) renderPage(currentPage + 1); }

function zoomIn() {
    scale = Math.min(scale + 0.25, 4.0);
    zoomLevelEl.textContent = Math.round(scale / 1.5 * 100) + '%';
    renderPage(currentPage);
}

function zoomOut() {
    scale = Math.max(scale - 0.25, 0.5);
    zoomLevelEl.textContent = Math.round(scale / 1.5 * 100) + '%';
    renderPage(currentPage);
}

// ── Chat ──
const CITE_ICON = '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M19.5 14.25v-2.625a3.375 3.375 0 00-3.375-3.375h-1.5A1.125 1.125 0 0113.5 7.125v-1.5a3.375 3.375 0 00-3.375-3.375H8.25m2.25 0H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 00-9-9z" /></svg>';

function renderLatex(text) {
    // Render display math: $$ ... $$ or \[ ... \]
    text = text.replace(/\$\$([\s\S]+?)\$\$/g, (match, math) => {
        try { return katex.renderToString(math.trim(), { displayMode: true, throwOnError: false }); }
        catch (e) { return match; }
    });
    text = text.replace(/\\\[([\s\S]+?)\\\]/g, (match, math) => {
        try { return katex.renderToString(math.trim(), { displayMode: true, throwOnError: false }); }
        catch (e) { return match; }
    });

    // Render inline math: $ ... $ (not $$) or \( ... \)
    text = text.replace(/\\\((.+?)\\\)/g, (match, math) => {
        try { return katex.renderToString(math.trim(), { displayMode: false, throwOnError: false }); }
        catch (e) { return match; }
    });
    text = text.replace(/(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)/g, (match, math) => {
        try { return katex.renderToString(math.trim(), { displayMode: false, throwOnError: false }); }
        catch (e) { return match; }
    });

    // Render bare LaTeX commands like \Psi, \Phi, \alpha etc. that aren't inside $ delimiters
    text = text.replace(/(?<![a-zA-Z])\\(Psi|Phi|phi|psi|alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|chi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Omega|ldots|cdots|dots|infty|nabla|partial|forall|exists|sum|prod|int|langle|rangle|mathcal|mathbb|mathrm|text|frac|sqrt|hat|bar|tilde|vec)(?:\{[^}]*\}|[^a-zA-Z{]|$)/g, (match) => {
        try { return katex.renderToString(match.trim(), { displayMode: false, throwOnError: false }); }
        catch (e) { return match; }
    });

    return text;
}

function renderMarkdownContent(content) {
    let processed = content;

    // 1. Extract math blocks to protect them from markdown parsing
    const mathMap = [];
    // Display math: $$ ... $$
    processed = processed.replace(/\$\$([\s\S]+?)\$\$/g, (match) => {
        const idx = mathMap.length;
        mathMap.push(match);
        return `%%MATH_${idx}%%`;
    });
    // Display math: \[ ... \]
    processed = processed.replace(/\\\[([\s\S]+?)\\\]/g, (match) => {
        const idx = mathMap.length;
        mathMap.push(match);
        return `%%MATH_${idx}%%`;
    });
    // Inline math: \( ... \)
    processed = processed.replace(/\\\((.+?)\\\)/g, (match) => {
        const idx = mathMap.length;
        mathMap.push(match);
        return `%%MATH_${idx}%%`;
    });
    // Inline math: $ ... $ (single)
    processed = processed.replace(/(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)/g, (match) => {
        const idx = mathMap.length;
        mathMap.push(match);
        return `%%MATH_${idx}%%`;
    });
    // Bare LaTeX commands like \Psi(...), \Phi, H_v, D_{<t} etc.
    processed = processed.replace(/(?<![a-zA-Z])\\(Psi|Phi|phi|psi|alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|chi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Omega|ldots|cdots|dots|infty|nabla|partial|forall|exists|sum|prod|int|langle|rangle|mathcal|mathbb|mathrm|text|frac|sqrt|hat|bar|tilde|vec)(\{[^}]*\}|[^a-zA-Z{]|\b)/g, (match) => {
        const idx = mathMap.length;
        mathMap.push('$' + match.trim() + '$');
        return `%%MATH_${idx}%%`;
    });

    // 2. Extract citations
    const citeMap = [];
    processed = processed.replace(
        /\[Page\s+(\d+):\s*["\u201c](.+?)["\u201d]\]/gi,
        (match, page, quote) => {
            const idx = citeMap.length;
            citeMap.push({ page: parseInt(page), quote });
            return `%%CITE_${idx}%%`;
        }
    );
    processed = processed.replace(
        /\[Page\s+(\d+):\s*(.+?)\]/gi,
        (match, page, quote) => {
            const idx = citeMap.length;
            citeMap.push({ page: parseInt(page), quote: quote.trim() });
            return `%%CITE_${idx}%%`;
        }
    );

    // 3. Render markdown
    let html = marked.parse(processed, { breaks: true });

    // 4. Restore math and render with KaTeX
    html = html.replace(/%%MATH_(\d+)%%/g, (match, idx) => {
        const original = mathMap[parseInt(idx)];
        if (!original) return match;
        return renderLatex(original);
    });

    // 5. Replace citation placeholders with clickable chips
    html = html.replace(/%%CITE_(\d+)%%/g, (match, idx) => {
        const c = citeMap[parseInt(idx)];
        if (!c) return match;
        const safeQuote = c.quote.replace(/'/g, "\\'").replace(/"/g, '&quot;');
        return `<span class="citation-chip" onclick="jumpToPage(${c.page}, '${safeQuote}')" title="Page ${c.page}: ${escapeAttr(c.quote)}">${CITE_ICON} p.${c.page}</span>`;
    });

    return html;
}

function addMessage(role, content, citations, audioUrl) {
    const welcome = chatMessages.querySelector('.welcome-msg');
    if (welcome) welcome.remove();

    const div = document.createElement('div');
    div.className = `msg msg-${role}`;

    if (role === 'assistant') {
        div.innerHTML = renderMarkdownContent(content);

        // Structured citation chips at bottom
        if (citations && citations.length > 0) {
            const row = document.createElement('div');
            row.className = 'citations-row';
            citations.forEach(c => {
                const chip = document.createElement('span');
                chip.className = 'citation-chip';
                chip.innerHTML = `${CITE_ICON} Page ${c.page}`;
                chip.title = `Go to page ${c.page}: ${c.quote}`;
                chip.onclick = () => jumpToPage(c.page, c.quote);
                row.appendChild(chip);
            });
            div.appendChild(row);
        }

        if (audioUrl) {
            const audio = document.createElement('audio');
            audio.controls = true;
            audio.src = audioUrl;
            audio.autoplay = true;
            div.appendChild(audio);
        }
    } else {
        div.textContent = content;
    }

    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return div;
}

function addTypingIndicator() {
    const div = document.createElement('div');
    div.className = 'typing-indicator';
    div.id = 'typingIndicator';
    div.innerHTML = '<span></span><span></span><span></span>';
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

function removeTypingIndicator() {
    const el = document.getElementById('typingIndicator');
    if (el) el.remove();
}

function escapeHtml(text) {
    const d = document.createElement('div');
    d.textContent = text;
    return d.innerHTML;
}

function escapeAttr(text) {
    return text.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

async function sendMessage() {
    const text = chatInput.value.trim();
    if (!text || isProcessing) return;

    chatInput.value = '';
    const hasClip = !!pendingClipContext;
    const clipCtx = pendingClipContext;

    if (hasClip) {
        addMessage('user', `[Clip attached] ${text}`);
        removeClip();
    } else {
        addMessage('user', text);
    }

    isProcessing = true;
    sendBtn.disabled = true;

    await streamChat(text, clipCtx);

    isProcessing = false;
    sendBtn.disabled = false;
    chatInput.focus();
}

async function streamChat(message, clipCtx) {
    // Create the assistant message div for streaming
    const welcome = chatMessages.querySelector('.welcome-msg');
    if (welcome) welcome.remove();

    const div = document.createElement('div');
    div.className = 'msg msg-assistant';
    div.innerHTML = '<span class="stream-cursor">\u258C</span>';
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    let fullText = '';
    let pendingCitations = [];

    try {
        const body = {
            paper_id: PAPER_ID,
            chat_id: chatId,
            message: message,
            mode: 'text',
            current_page: currentPage,
        };
        if (clipCtx) body.clip_context = clipCtx;

        const resp = await fetch('/api/chat/stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });

        if (!resp.ok) {
            const err = await resp.json();
            div.innerHTML = renderMarkdownContent('Error: ' + (err.detail || 'Request failed'));
            return;
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop(); // keep incomplete line

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                try {
                    const data = JSON.parse(line.slice(6));

                    if (data.type === 'chat_id') {
                        chatId = data.chat_id;
                    } else if (data.type === 'token') {
                        fullText += data.content;
                        div.innerHTML = renderMarkdownContent(fullText) + '<span class="stream-cursor">\u258C</span>';
                        chatMessages.scrollTop = chatMessages.scrollHeight;
                    } else if (data.type === 'citations') {
                        pendingCitations = data.citations || [];
                    } else if (data.type === 'error') {
                        fullText += '\n\nError: ' + data.content;
                        div.innerHTML = renderMarkdownContent(fullText);
                    } else if (data.type === 'done') {
                        // Final render without cursor
                        div.innerHTML = renderMarkdownContent(fullText);

                        // Add citation row at bottom
                        if (pendingCitations.length > 0) {
                            const row = document.createElement('div');
                            row.className = 'citations-row';
                            pendingCitations.forEach(c => {
                                const chip = document.createElement('span');
                                chip.className = 'citation-chip';
                                chip.innerHTML = `${CITE_ICON} Page ${c.page}`;
                                chip.title = `Go to page ${c.page}: ${c.quote}`;
                                chip.onclick = () => jumpToPage(c.page, c.quote);
                                row.appendChild(chip);
                            });
                            div.appendChild(row);
                        }
                        chatMessages.scrollTop = chatMessages.scrollHeight;
                    }
                } catch (e) { /* skip bad JSON */ }
            }
        }
    } catch (e) {
        div.innerHTML = renderMarkdownContent('Error: ' + e.message);
    }
}

// ── Action Buttons ──
async function sendAction(mode) {
    if (isProcessing) return;

    let message = '';
    if (mode === 'summarize_page') {
        message = `Summarize page ${currentPage}`;
    } else if (mode === 'summarize_section') {
        openSectionOverlay();
        return;
    } else if (mode === 'contributions') {
        message = 'Extract contributions and limitations';
    }

    addMessage('user', message);
    isProcessing = true;
    sendBtn.disabled = true;

    await streamChat(message, null);

    isProcessing = false;
    sendBtn.disabled = false;
}

// ── Section Overlay ──
function openSectionOverlay() {
    const overlay = document.getElementById('sectionOverlay');
    const input = document.getElementById('sectionInput');
    overlay.style.display = 'flex';
    input.value = '';
    setTimeout(() => input.focus(), 50);
    input.onkeydown = (e) => {
        if (e.key === 'Enter') { e.preventDefault(); confirmSectionOverlay(); }
        if (e.key === 'Escape') closeSectionOverlay();
    };
}

function closeSectionOverlay() {
    document.getElementById('sectionOverlay').style.display = 'none';
}

async function confirmSectionOverlay() {
    const input = document.getElementById('sectionInput');
    const section = input.value.trim();
    if (!section) return;
    closeSectionOverlay();

    const message = `Summarize section: ${section}`;
    addMessage('user', message);
    isProcessing = true;
    sendBtn.disabled = true;
    await streamChat(message, null);
    isProcessing = false;
    sendBtn.disabled = false;
}

// ── Read Aloud — Continuous page-by-page TTS with yellow highlighting ──
let isReading = false;
let readingAudio = null;
let readingAnimFrame = null;
let readingPageText = '';
let readingWords = [];     // { word, startChar, endChar } for the page text
let readingItemMap = null;  // maps char positions in page text -> textItem indices

function stopReading() {
    isReading = false;
    if (readingAudio) {
        readingAudio.pause();
        readingAudio.removeAttribute('src');
        readingAudio.load();
    }
    if (readingAnimFrame) {
        cancelAnimationFrame(readingAnimFrame);
        readingAnimFrame = null;
    }
    highlightLayer.innerHTML = '';
    updateReadAloudBtn();
}

function updateReadAloudBtn() {
    const btn = document.getElementById('readAloudBtn');
    if (!btn) return;
    if (isReading) {
        btn.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M5.25 7.5A2.25 2.25 0 017.5 5.25h9a2.25 2.25 0 012.25 2.25v9a2.25 2.25 0 01-2.25 2.25h-9a2.25 2.25 0 01-2.25-2.25v-9z" /></svg> Stop Reading';
        btn.classList.add('reading-active');
    } else {
        btn.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M19.114 5.636a9 9 0 010 12.728M16.463 8.288a5.25 5.25 0 010 7.424M6.75 8.25l4.72-4.72a.75.75 0 011.28.53v15.88a.75.75 0 01-1.28.53l-4.72-4.72H4.51c-.88 0-1.704-.507-1.938-1.354A9.01 9.01 0 012.25 12c0-.83.112-1.633.322-2.396C2.806 8.756 3.63 8.25 4.51 8.25H6.75z" /></svg> Read Aloud';
        btn.classList.remove('reading-active');
    }
}

async function readAloud() {
    // Toggle off if already reading
    if (isReading) {
        stopReading();
        return;
    }

    // Create Audio element NOW during the user click — this unlocks autoplay
    if (!readingAudio) {
        readingAudio = new Audio();
    }
    // Play a tiny silent buffer to unlock the audio context on this user gesture
    readingAudio.src = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA=';
    await readingAudio.play().catch(() => {});
    readingAudio.pause();

    isReading = true;
    updateReadAloudBtn();
    addMessage('user', `Reading aloud from page ${currentPage}...`);

    // Read pages sequentially starting from currentPage
    for (let page = currentPage; page <= totalPages; page++) {
        if (!isReading) break;

        // Navigate to the page
        await renderPage(page);
        document.getElementById('pdfContainer').scrollTop = 0;

        // Fetch page TTS
        addTypingIndicator();
        let data;
        try {
            const resp = await fetch(`/api/tts/page/${PAPER_ID}/${page}`);
            data = await resp.json();
            removeTypingIndicator();
            if (!resp.ok) {
                addMessage('assistant', `Page ${page}: ${data.detail || 'TTS error'}`);
                continue;
            }
        } catch (e) {
            removeTypingIndicator();
            addMessage('assistant', `Page ${page} error: ${e.message}`);
            continue;
        }

        if (!isReading) break;

        // Build word-to-textItem mapping for this page
        readingPageText = data.text;
        lastHighlightedLineIdx = -1;
        buildReadingWordMap();

        // Play audio and animate highlights
        const finished = await playPageAudio(data.audio_url, data.text);
        if (!finished) break; // stopped by user
    }

    if (isReading) {
        addMessage('assistant', 'Finished reading the paper.');
    }
    stopReading();
}

function buildReadingWordMap() {
    // Group text items into lines based on Y position
    // Each "line" is a set of text items at roughly the same vertical position
    readingWords = []; // repurpose: array of line groups
    if (!currentTextItems.length) return;

    let lines = [];
    let currentLine = [currentTextItems[0]];
    let currentY = currentTextItems[0].y;

    for (let i = 1; i < currentTextItems.length; i++) {
        const item = currentTextItems[i];
        // If Y position differs by more than half the font height, it's a new line
        if (Math.abs(item.y - currentY) > (item.h * 0.5)) {
            lines.push(currentLine);
            currentLine = [item];
            currentY = item.y;
        } else {
            currentLine.push(item);
        }
    }
    if (currentLine.length) lines.push(currentLine);

    // Build a total character count for proportional progress mapping
    let totalChars = 0;
    lines.forEach(line => {
        line.forEach(item => { totalChars += item.str.length; });
    });

    readingItemMap = { lines, totalChars };
}

let lastHighlightedLineIdx = -1;

function highlightReadingProgress(progress) {
    if (!readingItemMap || !readingItemMap.lines.length) return;

    const { lines, totalChars } = readingItemMap;

    // Map audio progress to a character offset
    const targetChar = Math.floor(progress * totalChars);

    // Find which line contains this character offset
    let charsSoFar = 0;
    let lineIdx = 0;
    for (let i = 0; i < lines.length; i++) {
        let lineChars = 0;
        lines[i].forEach(item => { lineChars += item.str.length; });
        if (charsSoFar + lineChars > targetChar) {
            lineIdx = i;
            break;
        }
        charsSoFar += lineChars;
        lineIdx = i;
    }

    // Don't re-render if we're still on the same line
    if (lineIdx === lastHighlightedLineIdx) return;
    lastHighlightedLineIdx = lineIdx;

    highlightLayer.innerHTML = '';

    // Highlight the current line's text items
    const lineItems = lines[lineIdx];
    if (!lineItems || !lineItems.length) return;

    const layerRect = highlightLayer.getBoundingClientRect();

    lineItems.forEach(item => {
        if (!item.el) return;
        const rect = item.el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;
        const div = document.createElement('div');
        div.className = 'highlight-rect yellow';
        div.style.left = (rect.left - layerRect.left) + 'px';
        div.style.top = (rect.top - layerRect.top) + 'px';
        div.style.width = rect.width + 'px';
        div.style.height = rect.height + 'px';
        highlightLayer.appendChild(div);
    });

    // Scroll the highlighted line into view
    const firstHighlight = highlightLayer.querySelector('.highlight-rect');
    if (firstHighlight) {
        const container = document.getElementById('pdfContainer');
        const hlRect = firstHighlight.getBoundingClientRect();
        const contRect = container.getBoundingClientRect();
        if (hlRect.bottom > contRect.bottom - 60 || hlRect.top < contRect.top + 60) {
            container.scrollTop += (hlRect.top - contRect.top) - contRect.height / 3;
        }
    }
}

function playPageAudio(audioUrl, pageText) {
    return new Promise((resolve) => {
        console.log('Playing audio:', audioUrl);
        let animStarted = false;
        let resolved = false;

        function done(result) {
            if (resolved) return;
            resolved = true;
            if (readingAnimFrame) { cancelAnimationFrame(readingAnimFrame); readingAnimFrame = null; }
            highlightLayer.innerHTML = '';
            // Remove one-time listeners
            readingAudio.onplaying = null;
            readingAudio.onended = null;
            readingAudio.onerror = null;
            resolve(result);
        }

        function animateHighlight() {
            if (!isReading || !readingAudio) { done(false); return; }
            if (readingAudio.duration && readingAudio.currentTime) {
                const progress = readingAudio.currentTime / readingAudio.duration;
                highlightReadingProgress(progress);
            }
            readingAnimFrame = requestAnimationFrame(animateHighlight);
        }

        readingAudio.onplaying = () => {
            console.log('Audio playing');
            if (!animStarted) { animStarted = true; animateHighlight(); }
        };

        readingAudio.onended = () => {
            console.log('Audio ended');
            done(true);
        };

        readingAudio.onerror = () => {
            console.error('Audio error:', readingAudio.error);
            addMessage('assistant', 'Audio playback error.');
            done(false);
        };

        // Reuse the already-unlocked Audio element — just swap src
        readingAudio.src = audioUrl;
        readingAudio.play().catch(e => {
            console.error('Audio play() rejected:', e);
            addMessage('assistant', 'Could not play audio: ' + e.message);
            done(false);
        });
    });
}


// ── Clip Tool — Drag-to-select region on PDF ──
let isClipMode = false;
let clipDragging = false;
let clipStartX = 0, clipStartY = 0;
let pendingClipContext = null;  // Extracted text from clipped region

const clipOverlay = document.getElementById('clipOverlay');
const clipSelection = document.getElementById('clipSelection');
const clipBtn = document.getElementById('clipBtn');
const clipPreview = document.getElementById('clipPreview');
const clipPreviewImg = document.getElementById('clipPreviewImg');
const clipPreviewPage = document.getElementById('clipPreviewPage');
const clipPreviewStatus = document.getElementById('clipPreviewStatus');

function toggleClipMode() {
    isClipMode = !isClipMode;
    clipBtn.classList.toggle('active', isClipMode);
    clipOverlay.style.display = isClipMode ? 'block' : 'none';
    clipSelection.style.display = 'none';

    if (isClipMode) {
        clipOverlay.onmousedown = clipMouseDown;
        clipOverlay.onmousemove = clipMouseMove;
        clipOverlay.onmouseup = clipMouseUp;
    } else {
        clipOverlay.onmousedown = null;
        clipOverlay.onmousemove = null;
        clipOverlay.onmouseup = null;
    }
}

function clipMouseDown(e) {
    e.preventDefault();
    const rect = pageWrapper.getBoundingClientRect();
    clipStartX = e.clientX - rect.left;
    clipStartY = e.clientY - rect.top;
    clipDragging = true;
    clipSelection.style.display = 'block';
    clipSelection.style.left = clipStartX + 'px';
    clipSelection.style.top = clipStartY + 'px';
    clipSelection.style.width = '0px';
    clipSelection.style.height = '0px';
}

function clipMouseMove(e) {
    if (!clipDragging) return;
    e.preventDefault();
    const rect = pageWrapper.getBoundingClientRect();
    const curX = e.clientX - rect.left;
    const curY = e.clientY - rect.top;

    const x = Math.min(clipStartX, curX);
    const y = Math.min(clipStartY, curY);
    const w = Math.abs(curX - clipStartX);
    const h = Math.abs(curY - clipStartY);

    clipSelection.style.left = x + 'px';
    clipSelection.style.top = y + 'px';
    clipSelection.style.width = w + 'px';
    clipSelection.style.height = h + 'px';
}

function clipMouseUp(e) {
    if (!clipDragging) return;
    clipDragging = false;

    const rect = pageWrapper.getBoundingClientRect();
    const curX = e.clientX - rect.left;
    const curY = e.clientY - rect.top;

    const x = Math.min(clipStartX, curX);
    const y = Math.min(clipStartY, curY);
    const w = Math.abs(curX - clipStartX);
    const h = Math.abs(curY - clipStartY);

    // Ignore tiny selections (accidental clicks)
    if (w < 10 || h < 10) {
        clipSelection.style.display = 'none';
        return;
    }

    // Crop the selected region from the PDF canvas
    captureClip(x, y, w, h);

    // Exit clip mode
    toggleClipMode();
}

function captureClip(x, y, w, h) {
    const canvas = pdfCanvas;
    const cropCanvas = document.createElement('canvas');
    cropCanvas.width = w;
    cropCanvas.height = h;
    const ctx = cropCanvas.getContext('2d');
    ctx.drawImage(canvas, x, y, w, h, 0, 0, w, h);

    const dataUrl = cropCanvas.toDataURL('image/png');

    // Show attachment preview
    clipPreviewImg.src = dataUrl;
    clipPreviewPage.textContent = currentPage;
    clipPreviewStatus.textContent = 'Analyzing...';
    clipPreviewStatus.className = 'clip-preview-status';
    clipPreview.style.display = 'flex';
    pendingClipContext = null;

    // Focus the chat input so user can type a question
    chatInput.placeholder = 'Ask about this clipped region...';
    chatInput.focus();

    // Send clip for analysis in background
    sendClipForAnalysis(dataUrl);
}

async function sendClipForAnalysis(dataUrl) {
    try {
        const resp = await fetch('/api/clip', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                image_data: dataUrl,
                page_number: currentPage,
                paper_id: PAPER_ID,
            }),
        });
        const data = await resp.json();

        if (!resp.ok) {
            clipPreviewStatus.textContent = 'Analysis failed: ' + (data.detail || 'error');
            clipPreviewStatus.className = 'clip-preview-status error';
            return;
        }

        pendingClipContext = data.extracted_text;
        clipPreviewStatus.textContent = 'Ready — type your question and send';
        clipPreviewStatus.className = 'clip-preview-status ready';
    } catch (e) {
        clipPreviewStatus.textContent = 'Error: ' + e.message;
        clipPreviewStatus.className = 'clip-preview-status error';
    }
}

function removeClip() {
    pendingClipContext = null;
    clipPreview.style.display = 'none';
    clipPreviewImg.src = '';
    chatInput.placeholder = 'Ask about the paper...';
}


// ── Chat History ──
const chatHistoryPanel = document.getElementById('chatHistoryPanel');
const chatHistoryList = document.getElementById('chatHistoryList');
let chatHistoryOpen = false;

function toggleChatHistory() {
    chatHistoryOpen = !chatHistoryOpen;
    if (chatHistoryOpen) {
        chatHistoryPanel.style.display = 'block';
        loadChatHistory();
    } else {
        chatHistoryPanel.style.display = 'none';
    }
}

async function loadChatHistory() {
    chatHistoryList.innerHTML = '<div style="padding:0.5rem 0.75rem;color:var(--text-dim);font-size:0.8rem;">Loading...</div>';
    try {
        const resp = await fetch(`/api/papers/${PAPER_ID}/chats`);
        const chats = await resp.json();

        chatHistoryList.innerHTML = '';

        if (!chats.length) {
            chatHistoryList.innerHTML = '<div style="padding:0.5rem 0.75rem;color:var(--text-dim);font-size:0.8rem;">No previous chats</div>';
            return;
        }

        chats.forEach(c => {
            const btn = document.createElement('button');
            btn.className = 'chat-hist-item' + (c.id === chatId ? ' active' : '');
            btn.innerHTML = `
                <span class="chat-hist-preview">${escapeHtml(c.preview)}</span>
                <span class="chat-hist-count">${c.message_count} msgs</span>
            `;
            btn.onclick = () => loadChat(c.id);
            chatHistoryList.appendChild(btn);
        });
    } catch (e) {
        chatHistoryList.innerHTML = '<div style="padding:0.5rem 0.75rem;color:var(--error);font-size:0.8rem;">Failed to load</div>';
    }
}

async function loadChat(loadChatId) {
    try {
        const resp = await fetch(`/api/chats/${loadChatId}/messages`);
        const data = await resp.json();

        // Clear current messages
        chatMessages.innerHTML = '';
        chatId = data.chat_id;

        // Render all messages
        data.messages.forEach(msg => {
            if (msg.role === 'user') {
                addMessage('user', msg.content);
            } else {
                addMessage('assistant', msg.content, msg.citations, msg.audio_url);
            }
        });

        // Close the panel and refresh it
        chatHistoryOpen = false;
        chatHistoryPanel.style.display = 'none';
    } catch (e) {
        console.error('Failed to load chat:', e);
    }
}

function startNewChat() {
    chatId = null;
    chatMessages.innerHTML = `
        <div class="welcome-msg">
            <p>Ask me anything about this paper. I'll answer with citations you can click to jump to the relevant page and see highlighted text.</p>
        </div>
    `;
    // Close history panel if open
    chatHistoryOpen = false;
    chatHistoryPanel.style.display = 'none';
    chatInput.focus();
}

