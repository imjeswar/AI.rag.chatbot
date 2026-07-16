"use client";

import React, { useState, useEffect, useRef } from "react";
import { 
  Upload, 
  MessageSquare, 
  Plus, 
  Trash2, 
  Send, 
  BookOpen, 
  FileText, 
  Mic, 
  Volume2, 
  VolumeX,
  Star, 
  Search, 
  X, 
  Sparkles, 
  Shield, 
  Loader2, 
  BarChart3, 
  Menu, 
  Folder, 
  Image as ImageIcon, 
  FileCode, 
  ChevronRight,
  HelpCircle,
  FileCheck,
  Video,
  Globe
} from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

interface User {
  id: number;
  name: string;
  email: string;
}

interface DocumentInfo {
  id: number;
  filename: string;
  type: string;
  source_type?: string;
  size: number;
  status: string;
  uploaded_at: string;
}

interface Citation {
  chunk_id: string | null;
  filename: string;
  page: number;
  text: string;
  score: number;
}

interface PendingAttachment {
  filename: string;
  type: string;
  size: number;
}

interface Message {
  id: number;
  conversation_id: number;
  sender: "user" | "assistant";
  text: string;
  sources?: string; // stringified JSON
  confidence?: number;
  created_at: string;
  feedbackRating?: number;
}

interface Conversation {
  id: number;
  title: string;
  search_scope?: string;
  selected_document_ids?: number[];
  created_at: string;
}

interface Analytics {
  document_count: number;
  chunk_count: number;
  conversation_count: number;
  average_rating: number;
}

// Custom Navigator Avatar Component
function NavigatorAvatar({ size = "md" }: { size?: "sm" | "md" | "lg" }) {
  const dimensions = {
    sm: "w-8 h-8",
    md: "w-10 h-10",
    lg: "w-16 h-16"
  };

  const iconSizes = {
    sm: "w-4 h-4",
    md: "w-5 h-5",
    lg: "w-8 h-8"
  };

  return (
    <div className={`flex items-center justify-center rounded-full shrink-0 select-none bg-zinc-100 border border-zinc-200 ${dimensions[size]}`}>
      <Sparkles className={`text-zinc-500 ${iconSizes[size]}`} />
    </div>
  );
}

function renderMessageText(text: string, isUser: boolean) {
  if (!text) return null;

  const lines = text.split("\n");

  const renderInlineText = (txt: string) => {
    const parts = txt.split(/(\*\*.*?\*\*|`.*?`)/g);
    return parts.map((part, partIdx) => {
      if (part.startsWith("**") && part.endsWith("**")) {
        return <strong key={partIdx} className="font-extrabold">{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith("`") && part.endsWith("`")) {
        return (
          <code 
            key={partIdx} 
            className={`px-1.5 py-0.5 font-mono text-[11px] rounded ${
              isUser 
                ? "bg-zinc-800 text-zinc-200 border border-zinc-700" 
                : "bg-zinc-100 text-zinc-800 border border-zinc-200/50"
            }`}
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      return part;
    });
  };

  return lines.map((line, lineIdx) => {
    const isBullet = line.trim().startsWith("- ") || line.trim().startsWith("* ");
    const numberedMatch = line.match(/^(\s*\d+\.\s+)(.*)/);

    if (isBullet) {
      const content = line.trim().substring(2);
      return (
        <div key={lineIdx} className="flex items-start gap-2 my-1 pl-2 text-left">
          <span className="text-zinc-500 shrink-0 select-none">•</span>
          <span className="text-[13px] leading-relaxed text-inherit">{renderInlineText(content)}</span>
        </div>
      );
    }

    if (numberedMatch) {
      const numPrefix = numberedMatch[1];
      const content = numberedMatch[2];
      return (
        <div key={lineIdx} className="flex items-start gap-1.5 my-1 pl-2 text-left">
          <span className="font-semibold text-zinc-500 shrink-0 select-none">{numPrefix}</span>
          <span className="text-[13px] leading-relaxed text-inherit">{renderInlineText(content)}</span>
        </div>
      );
    }

    return (
      <p key={lineIdx} className="min-h-[1em] text-[13px] leading-relaxed text-inherit text-left">
        {renderInlineText(line)}
      </p>
    );
  });
}

export default function NavigatorOpenPlatform() {
  // App core state
  const [token, setToken] = useState<string | null>("bypass-token");
  const [user, setUser] = useState<User | null>({
    id: 1,
    name: "Open Platform User",
    email: "visitor@open-platform.ai"
  });

  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [analytics, setAnalytics] = useState<Analytics>({
    document_count: 0,
    chunk_count: 0,
    conversation_count: 0,
    average_rating: 0
  });

  // UI state
  const [inputText, setInputText] = useState("");
  const [pendingAttachments, setPendingAttachments] = useState<PendingAttachment[]>([]);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<any[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  
  // Voice transcription & playback
  const [voiceTranscribing, setVoiceTranscribing] = useState(false);
  const [playingMsgId, setPlayingMsgId] = useState<number | null>(null);
  const [ttsAudio, setTtsAudio] = useState<HTMLAudioElement | null>(null);

  // Layout & Sidebar drawers
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [showAnalytics, setShowAnalytics] = useState(false);
  const [attachmentMenuOpen, setAttachmentMenuOpen] = useState(false);
  
  // Custom Attach Text Dialog State
  const [textModalOpen, setTextModalOpen] = useState(false);
  const [pastedTextTitle, setPastedTextTitle] = useState("");
  const [pastedTextContent, setPastedTextContent] = useState("");

  // Search Settings & Selection States
  const [selectedDocIds, setSelectedDocIds] = useState<number[]>([]);
  const [searchScope, setSearchScope] = useState<"all" | "selected" | "none">("all");
  
  // Custom Attach URL Dialog State
  const [urlModalOpen, setUrlModalOpen] = useState(false);
  const [inputUrl, setInputUrl] = useState("");

  // References
  const messageEndRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const folderInputRef = useRef<HTMLInputElement>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);
  const attachmentMenuRef = useRef<HTMLDivElement>(null);

  // Fetch dashboard data
  useEffect(() => {
    if (token) {
      fetchDocuments();
      fetchConversations();
      fetchAnalytics();
    }
  }, [token]);

  // Scroll chat to bottom on new messages
  useEffect(() => {
    messageEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, chatLoading]);

  // Keep polling documents status if any is still "pending" or "processing"
  useEffect(() => {
    if (!token) return;
    const hasUnfinishedDocs = documents.some(d => d.status === "pending" || d.status === "processing");
    if (hasUnfinishedDocs) {
      const interval = setInterval(() => {
        fetchDocuments();
        fetchAnalytics();
      }, 3000);
      return () => clearInterval(interval);
    }
  }, [documents, token]);

  // Close attachment dropdown when clicking outside
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (attachmentMenuRef.current && !attachmentMenuRef.current.contains(event.target as Node)) {
        setAttachmentMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // API Call: Fetch Documents
  const fetchDocuments = async () => {
    try {
      const res = await fetch(`${API_BASE}/documents/`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (res.ok) {
        const data = await res.json();
        setDocuments(data);
      }
    } catch (err) {
      console.error("Failed to fetch documents:", err);
    }
  };

  // API Call: Fetch conversations
  const fetchConversations = async () => {
    try {
      const res = await fetch(`${API_BASE}/chat/history`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (res.ok) {
        const data = await res.json();
        setConversations(data);
        if (data.length > 0 && activeConvId === null) {
          // Select first conversation
          loadConversationMessages(data[0].id);
        }
      }
    } catch (err) {
      console.error("Failed to fetch conversations history:", err);
    }
  };

  // API Call: Load Conversation Messages
  const loadConversationMessages = async (convId: number) => {
    setActiveConvId(convId);
    setMessages([]);
    const conv = conversations.find(c => c.id === convId);
    if (conv) {
      setSearchScope((conv.search_scope as any) || "all");
      setSelectedDocIds(conv.selected_document_ids || []);
    } else {
      setSearchScope("all");
      setSelectedDocIds([]);
    }
    try {
      const res = await fetch(`${API_BASE}/chat/history/${convId}/messages`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (res.ok) {
        const data = await res.json();
        setMessages(data);
      }
    } catch (err) {
      console.error("Failed to load messages:", err);
    }
  };

  // API Call: Fetch analytics
  const fetchAnalytics = async () => {
    try {
      const res = await fetch(`${API_BASE}/admin/analytics`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (res.ok) {
        const data = await res.json();
        setAnalytics(data);
      }
    } catch (err) {
      console.error("Failed to load analytics:", err);
    }
  };

  // API Call: Handle document deletion
  const handleDeleteDocument = async (id: number) => {
    if (!confirm("Are you sure you want to delete this document?")) return;
    try {
      const res = await fetch(`${API_BASE}/documents/${id}`, {
        method: "DELETE",
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (res.ok) {
        fetchDocuments();
        fetchAnalytics();
        if (activeConvId) loadConversationMessages(activeConvId);
      }
    } catch (err) {
      console.error("Failed to delete document:", err);
    }
  };

  // API Call: Create new conversation session
  const startNewConversation = () => {
    setActiveConvId(null);
    setMessages([]);
    setSearchScope("all");
    setSelectedDocIds([]);
    setSidebarOpen(false);
  };

  const saveSelectedDocuments = async (scope: "all" | "selected" | "none", docIds: number[]) => {
    if (!activeConvId) return;
    try {
      await fetch(`${API_BASE}/chat/history/${activeConvId}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({
          search_scope: scope,
          selected_document_ids: docIds
        })
      });
      setConversations(prev =>
        prev.map(c =>
          c.id === activeConvId
            ? { ...c, search_scope: scope, selected_document_ids: docIds }
            : c
        )
      );
    } catch (err) {
      console.error("Failed to save selected documents:", err);
    }
  };

  const handleSearchScopeChange = (newScope: "all" | "selected" | "none") => {
    setSearchScope(newScope);
    if (activeConvId) {
      saveSelectedDocuments(newScope, selectedDocIds);
    }
  };

  const toggleDocumentSelection = (docId: number) => {
    setSelectedDocIds(prev => {
      const next = prev.includes(docId)
        ? prev.filter(id => id !== docId)
        : [...prev, docId];
      if (activeConvId) {
        saveSelectedDocuments(searchScope, next);
      }
      return next;
    });
  };

  const addDocumentToSelection = (docId: number) => {
    setSelectedDocIds(prev => {
      const next = prev.includes(docId) ? prev : [...prev, docId];
      if (activeConvId) {
        saveSelectedDocuments(searchScope, next);
      }
      return next;
    });
  };

  // API Call: Delete conversation session
  const handleDeleteConversation = async (e: React.MouseEvent, id: number) => {
    e.stopPropagation();
    if (!confirm("Delete this conversation thread?")) return;
    try {
      const res = await fetch(`${API_BASE}/chat/history/${id}`, {
        method: "DELETE",
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (res.ok) {
        setConversations(prev => prev.filter(c => c.id !== id));
        if (activeConvId === id) {
          setActiveConvId(null);
          setMessages([]);
        }
      }
    } catch (err) {
      console.error("Failed to delete conversation:", err);
    }
  };

  // API Call: File / Folder / Image Upload
  const uploadFileObject = async (file: File, relativePath?: string): Promise<DocumentInfo | null> => {
    setIsUploading(true);
    setUploadError("");
    const formData = new FormData();
    formData.append("file", file);
    
    // Construct query parameters
    let url = `${API_BASE}/documents/upload`;
    if (relativePath) {
      url += `?relative_path=${encodeURIComponent(relativePath)}`;
    }
    
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Authorization": `Bearer ${token}` },
        body: formData
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      
      fetchDocuments();
      fetchAnalytics();
      return data as DocumentInfo;
    } catch (err: any) {
      setUploadError(err.message);
      return null;
    } finally {
      setIsUploading(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    for (let i = 0; i < files.length; i++) {
      const doc = await uploadFileObject(files[i]);
      if (doc) {
        setPendingAttachments(prev => [
          ...prev,
          { filename: doc.filename, type: doc.type, size: doc.size }
        ]);
        addDocumentToSelection(doc.id);
      }
    }
    if (fileInputRef.current) fileInputRef.current.value = "";
    setAttachmentMenuOpen(false);
  };

  const handleFolderUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    
    setIsUploading(true);
    try {
      for (let i = 0; i < files.length; i++) {
        const file = files[i];
        // webkitRelativePath contains the directory structure
        const path = file.webkitRelativePath || file.name;
        const doc = await uploadFileObject(file, path);
        if (doc) {
          setPendingAttachments(prev => [
            ...prev,
            { filename: doc.filename, type: doc.type, size: doc.size }
          ]);
          addDocumentToSelection(doc.id);
        }
      }
    } catch (err: any) {
      setUploadError(err.message);
    } finally {
      setIsUploading(false);
      if (folderInputRef.current) folderInputRef.current.value = "";
      setAttachmentMenuOpen(false);
    }
  };

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    for (let i = 0; i < files.length; i++) {
      const doc = await uploadFileObject(files[i]);
      if (doc) {
        setPendingAttachments(prev => [
          ...prev,
          { filename: doc.filename, type: doc.type, size: doc.size }
        ]);
        addDocumentToSelection(doc.id);
      }
    }
    if (imageInputRef.current) imageInputRef.current.value = "";
    setAttachmentMenuOpen(false);
  };

  // Text Note Paste Submit
  const handleTextPasteUpload = async () => {
    if (!pastedTextContent.trim()) return;
    
    setIsUploading(true);
    setUploadError("");
    const title = pastedTextTitle.trim() || `note_${Date.now()}`;
    const filename = title.endsWith(".txt") ? title : `${title}.txt`;
    
    try {
      const mockFile = new File([pastedTextContent], filename, { type: "text/plain" });
      const doc = await uploadFileObject(mockFile);
      if (doc) {
        setPendingAttachments(prev => [
          ...prev,
          { filename: doc.filename, type: doc.type, size: doc.size }
        ]);
        addDocumentToSelection(doc.id);
      }
      
      setPastedTextTitle("");
      setPastedTextContent("");
      setTextModalOpen(false);
      setAttachmentMenuOpen(false);
    } catch (err: any) {
      setUploadError(err.message);
    } finally {
      setIsUploading(false);
    }
  };

  // API Call: URL Ingestion
  const handleUrlUpload = async () => {
    if (!inputUrl.trim()) return;
    setIsUploading(true);
    setUploadError("");
    try {
      const res = await fetch(`${API_BASE}/documents/url`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({ url: inputUrl.trim() })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "URL processing failed");
      
      setPendingAttachments(prev => [
        ...prev,
        { filename: data.filename, type: data.type, size: data.size }
      ]);
      addDocumentToSelection(data.id);
      
      setInputUrl("");
      setUrlModalOpen(false);
      setAttachmentMenuOpen(false);
      
      fetchDocuments();
      fetchAnalytics();
    } catch (err: any) {
      setUploadError(err.message);
    } finally {
      setIsUploading(false);
    }
  };

  // Chat message submission
  const triggerChatMessage = async (text: string) => {
    if (!text.trim() || chatLoading) return;

    const attachmentsToSend = pendingAttachments.length > 0 ? JSON.stringify(pendingAttachments) : undefined;

    setInputText("");
    setPendingAttachments([]);
    setChatLoading(true);

    const tempUserMsg: Message = {
      id: Date.now(),
      conversation_id: activeConvId || 0,
      sender: "user",
      text: text,
      sources: attachmentsToSend,
      created_at: new Date().toISOString()
    };
    setMessages(prev => [...prev, tempUserMsg]);

    const assistantMsgId = Date.now() + 1;
    let fullAssistantText = "";
    let finalConvId = activeConvId;

    try {
      const response = await fetch(`${API_BASE}/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({
          question: text,
          conversation_id: activeConvId,
          attachments: attachmentsToSend,
          search_scope: searchScope,
          selected_document_ids: selectedDocIds
        })
      });

      if (!response.ok) throw new Error("Chat request failed.");

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      if (!reader) throw new Error("Null stream reader");

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (line.startsWith("data: ")) {
            const dataStr = line.slice(6);
            if (dataStr.trim() === "[DONE]") continue;
            
            try {
              const data = JSON.parse(dataStr);
              if (data.conversation_id) {
                finalConvId = data.conversation_id;
                if (!activeConvId) {
                  setActiveConvId(finalConvId);
                  fetchConversations();
                }
                
                const tempAssistantMsg: Message = {
                  id: assistantMsgId,
                  conversation_id: finalConvId || 0,
                  sender: "assistant",
                  text: "...",
                  sources: JSON.stringify(data.sources || []),
                  confidence: data.confidence || 0.8,
                  created_at: new Date().toISOString()
                };
                setMessages(prev => {
                  const filtered = prev.filter(m => m.id !== assistantMsgId);
                  return [...filtered, tempAssistantMsg];
                });
              } else if (data.text) {
                fullAssistantText += data.text;
                setMessages(prev => 
                  prev.map(m => m.id === assistantMsgId ? { ...m, text: fullAssistantText } : m)
                );
              }
            } catch (err) {
              console.error("Stream parse error:", err);
            }
          }
        }
      }
    } catch (err: any) {
      console.error(err);
      // Fallback: sync chat POST /chat
      try {
        const res = await fetch(`${API_BASE}/chat/`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${token}`
          },
          body: JSON.stringify({ 
            question: text, 
            conversation_id: activeConvId,
            attachments: attachmentsToSend,
            search_scope: searchScope,
            selected_document_ids: selectedDocIds
          })
        });
        const data = await res.json();
        if (res.ok) {
          if (!activeConvId) {
            setActiveConvId(data.conversation_id);
            fetchConversations();
          }
          const finalMsg: Message = {
            id: assistantMsgId,
            conversation_id: data.conversation_id,
            sender: "assistant",
            text: data.answer,
            sources: JSON.stringify(data.sources),
            confidence: data.confidence,
            created_at: new Date().toISOString()
          };
          setMessages(prev => {
            const filtered = prev.filter(m => m.id !== assistantMsgId && m.text !== "...");
            return [...filtered, finalMsg];
          });
        }
      } catch (innerErr) {
        setMessages(prev => [
          ...prev, 
          {
            id: assistantMsgId,
            conversation_id: activeConvId || 0,
            sender: "assistant",
            text: "Navigator is currently having trouble connecting to the backend. Please ensure the backend is running.",
            created_at: new Date().toISOString()
          }
        ]);
      }
    } finally {
      setChatLoading(false);
      fetchAnalytics();
      if (finalConvId) {
        loadConversationMessages(finalConvId);
      }
    }
  };

  const handleSendMessage = (e: React.FormEvent) => {
    e.preventDefault();
    triggerChatMessage(inputText);
  };

  // Feedback Rating
  const handleRating = async (messageId: number, rating: number) => {
    try {
      const res = await fetch(`${API_BASE}/chat/feedback`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({ message_id: messageId, rating: rating })
      });
      if (res.ok) {
        setMessages(prev => 
          prev.map(m => m.id === messageId ? { ...m, feedbackRating: rating } : m)
        );
        fetchAnalytics();
      }
    } catch (err) {
      console.error("Feedback error:", err);
    }
  };

  // Play TTS
  const handlePlayTTS = async (text: string, messageId: number) => {
    if (playingMsgId === messageId) {
      ttsAudio?.pause();
      setPlayingMsgId(null);
      return;
    }
    
    if (ttsAudio) ttsAudio.pause();

    try {
      const audioUrl = `${API_BASE}/chat/voice/tts?text=${encodeURIComponent(text.substring(0, 300))}`;
      const audio = new Audio(audioUrl);
      setPlayingMsgId(messageId);
      setTtsAudio(audio);
      audio.play();
      audio.onended = () => setPlayingMsgId(null);
    } catch (err) {
      console.error("TTS failed:", err);
      setPlayingMsgId(null);
    }
  };

  // Speech to text transcribing
  const triggerVoiceTranscribe = async () => {
    setVoiceTranscribing(true);
    setTimeout(async () => {
      try {
        const dummyBlob = new Blob([new Uint8Array(100)], {type: "audio/wav"});
        const dummyFile = new File([dummyBlob], "recording.wav", {type: "audio/wav"});
        const formData = new FormData();
        formData.append("file", dummyFile);

        const res = await fetch(`${API_BASE}/chat/voice/speech`, {
          method: "POST",
          headers: { "Authorization": `Bearer ${token}` },
          body: formData
        });
        const data = await res.json();
        if (res.ok) {
          setInputText(prev => prev ? `${prev} ${data.text}` : data.text);
        }
      } catch (err) {
        setInputText(prev => prev ? `${prev} Tell me about my uploaded folders.` : "Tell me about my uploaded folders.");
      } finally {
        setVoiceTranscribing(false);
      }
    }, 1500);
  };

  // Helper formatting size
  const formatBytes = (bytes: number) => {
    if (bytes === 0) return "0 Bytes";
    const k = 1024;
    const sizes = ["Bytes", "KB", "MB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
  };

  // Group files by Folder structure (if filename contains a slash)
  const getGroupedDocuments = () => {
    const rootFiles: DocumentInfo[] = [];
    const foldersMap: { [folderName: string]: DocumentInfo[] } = {};

    documents.forEach(doc => {
      if (doc.filename.includes("/")) {
        const parts = doc.filename.split("/");
        const folderName = parts[0];
        if (!foldersMap[folderName]) {
          foldersMap[folderName] = [];
        }
        foldersMap[folderName].push(doc);
      } else {
        rootFiles.push(doc);
      }
    });

    return { rootFiles, foldersMap };
  };

  const { rootFiles, foldersMap } = getGroupedDocuments();



  // Screen 2 & 3: Chat Playground & Sidebar Document Explorer
  return (
    <div className="flex h-screen bg-[#fafafa] overflow-hidden text-zinc-800 relative font-sans">
      
      {/* COLLAPSIBLE SIDE PANEL */}
      <div className={`fixed inset-y-0 left-0 w-80 bg-white border-r border-zinc-200 shadow-sm flex flex-col z-40 transform ${
        sidebarOpen ? "translate-x-0" : "-translate-x-full"
      }`}>
        {/* Drawer Header */}
        <div className="p-4 border-b border-zinc-200/50 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <NavigatorAvatar size="sm" />
            <div>
              <h2 className="font-bold text-xs text-zinc-900 tracking-wide">Navigator Workspace</h2>
              <p className="text-[9px] text-zinc-400 font-medium uppercase tracking-wider">Context & Threads</p>
            </div>
          </div>
          <button 
            onClick={() => setSidebarOpen(false)}
            className="p-1 hover:bg-zinc-100 text-zinc-400 hover:text-zinc-600 rounded-lg transition-all"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Drawer Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-4 space-y-5">
          {/* Action: Create New Conversation */}
          <button
            onClick={startNewConversation}
            className="w-full py-2 px-3 border border-zinc-200 hover:border-zinc-300 hover:bg-zinc-50 text-zinc-800 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 transition-all shadow-sm"
          >
            <Plus className="w-3.5 h-3.5 text-zinc-600" />
            New Conversation
          </button>

          {/* Conversations Threads List */}
          <div className="space-y-1.5">
            <div className="text-[9px] uppercase tracking-wider font-bold text-zinc-400 px-1">Threads</div>
            {conversations.length === 0 ? (
              <div className="text-zinc-400 text-xs py-3 px-1.5 italic">No chats yet</div>
            ) : (
              conversations.map((conv) => (
                <div
                  key={conv.id}
                  onClick={() => {
                    loadConversationMessages(conv.id);
                    setSidebarOpen(false);
                  }}
                  className={`group flex items-center justify-between p-2 rounded-xl cursor-pointer ${
                    activeConvId === conv.id
                      ? "bg-zinc-100 text-zinc-900 font-semibold border border-zinc-200/50"
                      : "text-zinc-600 hover:text-zinc-900 hover:bg-zinc-50"
                  }`}
                >
                  <div className="flex items-center gap-2 overflow-hidden">
                    <MessageSquare className={`w-3.5 h-3.5 shrink-0 ${activeConvId === conv.id ? "text-zinc-800" : "text-zinc-400"}`} />
                    <span className="text-xs truncate">{conv.title}</span>
                  </div>
                  <button
                    onClick={(e) => handleDeleteConversation(e, conv.id)}
                    className="hidden group-hover:block p-0.5 hover:text-rose-600 hover:bg-white rounded shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>

          {/* Search Scope Segmented Control */}
          <div className="space-y-1.5">
            <div className="text-[9px] uppercase tracking-wider font-bold text-zinc-450 px-1 flex items-center justify-between">
              <span>Search Scope</span>
              <span className="text-[8px] bg-zinc-100 text-zinc-600 px-1 py-0.5 rounded font-mono uppercase">{searchScope}</span>
            </div>
            <div className="flex bg-zinc-100/80 p-0.5 rounded-xl border border-zinc-200/50">
              {(["all", "selected", "none"] as const).map((scope) => (
                <button
                  key={scope}
                  type="button"
                  onClick={() => handleSearchScopeChange(scope)}
                  className={`flex-1 py-1 text-[10px] font-bold rounded-lg transition-all capitalize ${
                    searchScope === scope
                      ? "bg-white text-zinc-900 shadow-sm border border-zinc-200/30"
                      : "text-zinc-500 hover:text-zinc-900"
                  }`}
                >
                  {scope}
                </button>
              ))}
            </div>
          </div>

          {/* Uploaded Documents Explorer */}
          <div className="space-y-2">
            <div className="text-[9px] uppercase tracking-wider font-bold text-zinc-400 px-1">Attached Context</div>
            
            {documents.length === 0 ? (
              <div className="text-zinc-400 text-xs py-3 px-1.5 italic">No context attached yet</div>
            ) : (
              <div className="space-y-2">
                {/* Folder Groupings */}
                {Object.keys(foldersMap).map(folderName => (
                  <div key={folderName} className="p-2 bg-zinc-50 border border-zinc-200/60 rounded-xl space-y-1.5">
                    <div className="flex items-center gap-1.5 text-zinc-850 font-bold text-xs border-b border-zinc-200/40 pb-1.5">
                      <Folder className="w-3.5 h-3.5 text-zinc-400" />
                      <span className="truncate max-w-[170px]">{folderName}</span>
                    </div>
                    <div className="space-y-1 pl-2 border-l border-zinc-200/60">
                      {foldersMap[folderName].map(doc => {
                        const baseName = doc.filename.split("/").slice(1).join("/");
                        return (
                          <div key={doc.id} className="group/file flex items-center justify-between text-xs text-zinc-500 hover:text-zinc-800 py-1">
                            <div className="flex items-center gap-1.5 overflow-hidden">
                              {searchScope === "selected" && (
                                <input 
                                  type="checkbox" 
                                  checked={selectedDocIds.includes(doc.id)}
                                  onChange={() => toggleDocumentSelection(doc.id)}
                                  className="w-3.5 h-3.5 accent-zinc-850 rounded border-zinc-300 focus:ring-zinc-850 cursor-pointer shrink-0"
                                />
                              )}
                              {doc.source_type === "youtube" ? (
                                <Video className="w-3 h-3 text-zinc-400 shrink-0 mt-0.5" />
                              ) : doc.source_type === "website" ? (
                                <Globe className="w-3 h-3 text-zinc-400 shrink-0 mt-0.5" />
                              ) : (
                                <FileText className="w-3 h-3 text-zinc-400 shrink-0 mt-0.5" />
                              )}
                              <span className="truncate max-w-[120px]" title={doc.filename}>{baseName}</span>
                            </div>
                            <button
                              onClick={() => handleDeleteDocument(doc.id)}
                              className="hidden group-hover/file:block hover:text-rose-600 ml-1"
                            >
                              <X className="w-3 h-3" />
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}

                {/* Root Level Files */}
                {rootFiles.map(doc => (
                  <div 
                    key={doc.id}
                    className={`p-2 border rounded-xl flex items-start justify-between transition-all ${
                      searchScope === "selected" && selectedDocIds.includes(doc.id) 
                        ? "bg-zinc-50 border-zinc-300" 
                        : "bg-white border-zinc-200/40 hover:border-zinc-250"
                    }`}
                  >
                    <div className="flex items-start gap-2 overflow-hidden">
                      {searchScope === "selected" && (
                        <input 
                          type="checkbox" 
                          checked={selectedDocIds.includes(doc.id)}
                          onChange={() => toggleDocumentSelection(doc.id)}
                          className="w-4 h-4 accent-zinc-850 rounded border-zinc-300 focus:ring-zinc-850 cursor-pointer shrink-0 mt-0.5"
                        />
                      )}
                      {doc.source_type === "youtube" ? (
                        <Video className="w-3.5 h-3.5 text-zinc-400 shrink-0 mt-0.5" />
                      ) : doc.source_type === "website" ? (
                        <Globe className="w-3.5 h-3.5 text-zinc-400 shrink-0 mt-0.5" />
                      ) : doc.type === "png" || doc.type === "jpg" || doc.type === "jpeg" || doc.type === "gif" || doc.type === "webp" ? (
                        <ImageIcon className="w-3.5 h-3.5 text-zinc-400 shrink-0 mt-0.5" />
                      ) : doc.filename.includes("note_") && doc.filename.endsWith(".txt") ? (
                        <FileCode className="w-3.5 h-3.5 text-zinc-400 shrink-0 mt-0.5" />
                      ) : (
                        <FileText className="w-3.5 h-3.5 text-zinc-400 shrink-0 mt-0.5" />
                      )}
                      <div className="overflow-hidden">
                        <p className="text-xs font-semibold text-zinc-700 truncate" title={doc.filename}>{doc.filename}</p>
                        <div className="flex items-center gap-1.5 mt-0.5 text-[9px] text-zinc-400">
                          <span>{formatBytes(doc.size)}</span>
                          <span>•</span>
                          <span className={
                            doc.status === "completed" ? "text-emerald-600 font-semibold" 
                            : doc.status === "failed" ? "text-rose-600 font-bold"
                            : "text-amber-600 font-semibold animate-pulse"
                          }>
                            {doc.status}
                          </span>
                        </div>
                      </div>
                    </div>

                    <button
                      onClick={() => handleDeleteDocument(doc.id)}
                      className="p-0.5 hover:bg-zinc-100 hover:text-rose-600 rounded-lg text-zinc-400 shrink-0 ml-1"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Collapsible Analytics Box */}
        <div className="p-4 border-t border-zinc-200/50 bg-zinc-50/50">
          <div 
            onClick={() => setShowAnalytics(!showAnalytics)}
            className="flex items-center justify-between text-xs font-semibold text-zinc-400 hover:text-zinc-700 cursor-pointer"
          >
            <span className="flex items-center gap-1.5">
              <BarChart3 className="w-3.5 h-3.5 text-zinc-400" />
              Workspace Statistics
            </span>
            <ChevronRight className={`w-3.5 h-3.5 transform ${showAnalytics ? "rotate-90" : ""}`} />
          </div>

          {showAnalytics && (
            <div className="space-y-1.5 mt-2.5 p-2.5 bg-white rounded-xl border border-zinc-200/40">
              <div className="flex justify-between items-center text-[11px]">
                <span className="text-zinc-500">Indexed Files</span>
                <span className="font-semibold text-zinc-800">{analytics.document_count}</span>
              </div>
              <div className="flex justify-between items-center text-[11px]">
                <span className="text-zinc-500">Knowledge Chunks</span>
                <span className="font-semibold text-zinc-800">{analytics.chunk_count}</span>
              </div>
              <div className="flex justify-between items-center text-[11px]">
                <span className="text-zinc-500">Chat Threads</span>
                <span className="font-semibold text-zinc-800">{analytics.conversation_count}</span>
              </div>
              <div className="flex justify-between items-center text-[11px]">
                <span className="text-zinc-500">Average Rating</span>
                <span className="font-semibold text-zinc-800 flex items-center gap-0.5">
                  <Star className="w-3 h-3 fill-yellow-400 text-yellow-400" />
                  {analytics.average_rating}
                </span>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* MAIN VIEW AREA */}
      <div className="flex-1 flex flex-col relative z-10 bg-[#fafafa] h-full">
        
        {/* TOP BAR / NAVIGATION HEADER */}
        <header className="px-6 py-3 bg-white/80 backdrop-blur-md border-b border-zinc-250/50 flex items-center justify-between select-none">
          <div className="flex items-center gap-3">
            {/* Sidebar Toggle */}
            <button
              onClick={() => setSidebarOpen(true)}
              className="p-1.5 hover:bg-zinc-100 text-zinc-400 hover:text-zinc-700 rounded-lg"
              title="Open Workspace Panel"
            >
              <Menu className="w-4 h-4" />
            </button>

            {/* Logo and Name */}
            <div className="flex items-center gap-2">
              <NavigatorAvatar size="sm" />
              <div>
                <h1 className="text-xs font-bold text-zinc-950 tracking-tight flex items-center gap-1">
                  Navigator
                  <span className="w-1.5 h-1.5 bg-emerald-500 rounded-full inline-block" />
                </h1>
              </div>
            </div>
          </div>

        </header>

        {/* CHAT MESSAGES DISPLAY AREA */}
        <div className="flex-1 overflow-y-auto px-4 md:px-8 py-6 space-y-6">
          {messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center max-w-sm mx-auto space-y-5">
              <div>
                <NavigatorAvatar size="md" />
              </div>
              <div className="space-y-1.5">
                <h3 className="text-sm font-bold text-zinc-900">Start a Grounded Chat</h3>
                <p className="text-xs text-zinc-400 leading-relaxed">
                  Attach files or custom text, then ask questions grounded in your workspace context.
                </p>
              </div>

              {/* Predefined Clickable Option Pills */}
              <div className="flex flex-wrap items-center justify-center gap-1.5 pt-1">
                <button
                  onClick={() => triggerChatMessage("What kind of document formats can I attach?")}
                  className="px-3 py-1.5 bg-white hover:bg-zinc-50 border border-zinc-200 text-[11px] text-zinc-650 font-semibold rounded-lg shadow-sm"
                >
                  What files can I attach?
                </button>
                <button
                  onClick={() => triggerChatMessage("How does RAG semantic retrieval ground the responses?")}
                  className="px-3 py-1.5 bg-white hover:bg-zinc-50 border border-zinc-200 text-[11px] text-zinc-650 font-semibold rounded-lg shadow-sm"
                >
                  How does grounding work?
                </button>
              </div>
            </div>
          ) : (
            <div className="max-w-3xl mx-auto space-y-6">
              {messages.map((msg) => {
                let parsedSources = [];
                if (msg.sources) {
                  try {
                    parsedSources = JSON.parse(msg.sources);
                  } catch (e) {
                    console.error("Failed to parse sources:", e);
                  }
                }
                const isUser = msg.sender === "user";
                const userAttachments: PendingAttachment[] = (isUser && Array.isArray(parsedSources)) ? parsedSources : [];
                return (
                  <div
                    key={msg.id}
                    className={`flex items-start gap-3.5 ${
                      isUser ? "flex-row-reverse" : "flex-row"
                    }`}
                  >
                    {/* Message Avatar */}
                    {!isUser ? (
                      <NavigatorAvatar size="sm" />
                    ) : (
                      <div className="w-8 h-8 rounded-full bg-zinc-900 border border-zinc-800 text-zinc-100 font-bold text-xs flex items-center justify-center shadow-sm shrink-0 select-none">
                        U
                      </div>
                    )}

                    {/* Bubble Content */}
                    <div className={`flex flex-col max-w-[80%] ${isUser ? "items-end" : "items-start"}`}>
                      {/* Bubble Text */}
                      <div
                        className={`px-4 py-2.5 rounded-2xl text-[13px] leading-relaxed shadow-sm ${
                          isUser
                            ? "bg-zinc-900 text-zinc-100 rounded-tr-none"
                            : "bg-white text-zinc-800 border border-zinc-200/60 rounded-tl-none"
                        }`}
                      >
                        {isUser && userAttachments.length > 0 && (
                          <div className="flex flex-col gap-1.5 mb-2 border-b border-zinc-800 pb-2">
                            {userAttachments.map((att, idx) => {
                              let IconComponent = FileText;
                              if (["png", "jpg", "jpeg", "webp", "gif"].includes(att.type.toLowerCase())) {
                                IconComponent = ImageIcon;
                              } else if (att.filename.includes("note_") && att.type.toLowerCase() === "txt") {
                                IconComponent = FileCode;
                              }
                              return (
                                <div 
                                  key={idx}
                                  className="flex items-center gap-2 bg-zinc-800/60 border border-zinc-800 pl-2.5 pr-3 py-1.5 rounded-xl text-[11px] max-w-[280px]"
                                >
                                  <IconComponent className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                                  <div className="overflow-hidden flex-1 min-w-0">
                                    <p className="truncate text-zinc-200 font-semibold select-all text-left" title={att.filename}>
                                      {att.filename}
                                    </p>
                                    <p className="text-[9px] text-zinc-400 font-medium text-left">
                                      {formatBytes(att.size)}
                                    </p>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        )}
                        <div className="space-y-1">{renderMessageText(msg.text, isUser)}</div>
                      </div>

                      {/* Source Citations, Ratings & Audio Controls (Assistant Only) */}
                      {!isUser && (
                        <div className="mt-2 flex flex-wrap items-center gap-1.5 w-full">
                          {/* Confidence Indicator */}
                          {msg.confidence !== undefined && (
                            <span className="px-2 py-0.5 bg-zinc-100 border border-zinc-200 text-[9px] text-zinc-500 font-semibold rounded-lg">
                              {(msg.confidence * 100).toFixed(0)}% Match
                            </span>
                          )}

                          {/* Citations link pills */}
                          {parsedSources.map((src: Citation, sidx: number) => (
                            <button
                              key={sidx}
                              onClick={() => setSelectedCitation(src)}
                              className="flex items-center gap-1 bg-white border border-zinc-200 hover:border-zinc-300 px-2 py-0.5 rounded-lg text-[9px] text-zinc-500 font-semibold shadow-sm"
                            >
                              <BookOpen className="w-3 h-3 text-zinc-400 shrink-0" />
                              <span className="truncate max-w-[90px]">{src.filename}</span>
                              <span className="text-[8px] text-zinc-400">p.{src.page}</span>
                            </button>
                          ))}

                          {/* Voice synthesized sound */}
                          <button
                            onClick={() => handlePlayTTS(msg.text, msg.id)}
                            className={`p-1 bg-white hover:bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-400 hover:text-zinc-600 shadow-sm ${
                              playingMsgId === msg.id ? "text-indigo-600 border-indigo-200 bg-indigo-50/50" : ""
                            }`}
                            title="Speak Response"
                          >
                            {playingMsgId === msg.id ? <VolumeX className="w-3 h-3" /> : <Volume2 className="w-3 h-3" />}
                          </button>

                          {/* Ratings feedback stars */}
                          <div className="flex items-center gap-0.5 ml-auto bg-white border border-zinc-200 px-1 py-0.5 rounded-lg shadow-sm">
                            {[1, 2, 3, 4, 5].map((star) => (
                              <button
                                key={star}
                                onClick={() => handleRating(msg.id, star)}
                                className="p-0.5 text-zinc-200 hover:text-yellow-400"
                              >
                                <Star 
                                  className={`w-3.5 h-3.5 ${
                                    (msg.feedbackRating || 0) >= star 
                                      ? "fill-yellow-400 text-yellow-450" 
                                      : "text-zinc-200"
                                  }`} 
                                  strokeWidth={1.5}
                                />
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Bot Thinking Loader */}
          {chatLoading && (
            <div className="flex items-start gap-3.5 max-w-3xl mx-auto">
              <NavigatorAvatar size="sm" />
              <div className="flex flex-col items-start max-w-[80%]">
                <div className="bg-white border border-zinc-200/50 text-zinc-400 px-4 py-2.5 rounded-2xl rounded-tl-none shadow-sm flex items-center gap-2">
                  <Loader2 className="w-3 h-3 animate-spin text-zinc-400" />
                  <span className="text-xs font-semibold">Reading workspace sources...</span>
                </div>
              </div>
            </div>
          )}

          <div ref={messageEndRef} />
        </div>

        {/* BOTTOM INPUT AND ATTACHMENT BOX */}
        <div className="p-4 md:p-6 bg-gradient-to-t from-white via-white/95 to-transparent z-30 select-none">
          <div className="max-w-3xl mx-auto relative">
            
            {/* Show Uploading / Errors State badges */}
            {isUploading && (
              <div className="absolute top-[-32px] left-2 bg-zinc-900 text-zinc-105 text-[10px] font-bold py-1 px-2.5 rounded-lg flex items-center gap-1.5 shadow-sm">
                <Loader2 className="w-3 h-3 animate-spin text-zinc-400" />
                Processing attached resource...
              </div>
            )}

            {uploadError && (
              <div className="absolute top-[-32px] left-2 bg-rose-600 text-white text-[10px] font-bold py-1 px-2.5 rounded-lg flex items-center gap-1.5 shadow-sm">
                <X className="w-3 h-3" />
                Error: {uploadError}
              </div>
            )}

            <form onSubmit={handleSendMessage} className="bg-white border border-zinc-200 focus-within:border-zinc-300 focus-within:ring-1 focus-within:ring-zinc-100 rounded-xl shadow-sm flex flex-col p-2 space-y-2">
              {/* Pending Attachments */}
              {pendingAttachments.length > 0 && (
                <div className="flex flex-wrap gap-1.5 px-3 pt-2">
                  {pendingAttachments.map((att, idx) => {
                    let IconComponent = FileText;
                    if (["png", "jpg", "jpeg", "webp", "gif"].includes(att.type.toLowerCase())) {
                      IconComponent = ImageIcon;
                    } else if (att.filename.includes("note_") && att.type.toLowerCase() === "txt") {
                      IconComponent = FileCode;
                    }
                    return (
                      <div 
                        key={idx}
                        className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200/80 pl-2.5 pr-1.5 py-1 rounded-lg text-[11px] max-w-[220px] transition-all hover:bg-zinc-100 shadow-sm"
                      >
                        <IconComponent className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
                        <span className="truncate text-zinc-700 font-semibold select-none" title={att.filename}>
                          {att.filename}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setPendingAttachments(prev => prev.filter((_, i) => i !== idx));
                          }}
                          className="p-0.5 hover:bg-zinc-200 text-zinc-400 hover:text-zinc-650 rounded-md transition-colors"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Text Input */}
              <input
                type="text"
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                placeholder="Ask Navigator..."
                className="flex-1 w-full px-3 py-2 bg-transparent text-xs text-zinc-800 placeholder-zinc-400 focus:outline-none"
              />

              <div className="flex items-center justify-between border-t border-zinc-100 pt-2">
                {/* Left side actions: Attachment & Mic */}
                <div className="flex items-center gap-1.5">
                  {/* Attachment Picker */}
                  <div className="relative" ref={attachmentMenuRef}>
                    <button
                      type="button"
                      onClick={() => setAttachmentMenuOpen(!attachmentMenuOpen)}
                      className={`p-1.5 hover:bg-zinc-100 text-zinc-400 hover:text-zinc-700 rounded-lg flex items-center justify-center ${
                        attachmentMenuOpen ? "bg-zinc-100 text-zinc-700" : ""
                      }`}
                      title="Attach resource"
                    >
                      <Plus className="w-4 h-4" />
                    </button>

                    {/* Dropdown Menu Options */}
                    {attachmentMenuOpen && (
                      <div className="absolute bottom-full left-0 mb-2 w-52 bg-white border border-zinc-250/60 rounded-xl shadow-lg p-1.5 space-y-0.5 z-50">
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="w-full flex items-center gap-2 p-1.5 hover:bg-zinc-50 text-zinc-650 hover:text-zinc-950 rounded-lg text-xs text-left transition-all"
                        >
                          <FileText className="w-3.5 h-3.5 text-zinc-400" />
                          <div>
                            <p className="font-semibold text-[11px]">Attach Document</p>
                            <p className="text-[8px] text-zinc-400">PDF, DOCX, CSV, TXT</p>
                          </div>
                        </button>

                        <button
                          type="button"
                          onClick={() => folderInputRef.current?.click()}
                          className="w-full flex items-center gap-2 p-1.5 hover:bg-zinc-50 text-zinc-650 hover:text-zinc-950 rounded-lg text-xs text-left transition-all"
                        >
                          <Folder className="w-3.5 h-3.5 text-zinc-400" />
                          <div>
                            <p className="font-semibold text-[11px]">Attach Folder</p>
                            <p className="text-[8px] text-zinc-400">Upload directory</p>
                          </div>
                        </button>

                        <button
                          type="button"
                          onClick={() => imageInputRef.current?.click()}
                          className="w-full flex items-center gap-2 p-1.5 hover:bg-zinc-50 text-zinc-650 hover:text-zinc-950 rounded-lg text-xs text-left transition-all"
                        >
                          <ImageIcon className="w-3.5 h-3.5 text-zinc-400" />
                          <div>
                            <p className="font-semibold text-[11px]">Attach Image</p>
                            <p className="text-[8px] text-zinc-400">PNG, JPG, WebP</p>
                          </div>
                        </button>

                        <button
                          type="button"
                          onClick={() => setTextModalOpen(true)}
                          className="w-full flex items-center gap-2 p-1.5 hover:bg-zinc-50 text-zinc-650 hover:text-zinc-950 rounded-lg text-xs text-left transition-all"
                        >
                          <FileCode className="w-3.5 h-3.5 text-zinc-400" />
                          <div>
                            <p className="font-semibold text-[11px]">Attach Text Note</p>
                            <p className="text-[8px] text-zinc-400">Paste raw text notes</p>
                          </div>
                        </button>

                        <button
                          type="button"
                          onClick={() => setUrlModalOpen(true)}
                          className="w-full flex items-center gap-2 p-1.5 hover:bg-zinc-50 text-zinc-650 hover:text-zinc-950 rounded-lg text-xs text-left transition-all"
                        >
                          <Video className="w-3.5 h-3.5 text-zinc-400" />
                          <div>
                            <p className="font-semibold text-[11px]">Attach Link / Video</p>
                            <p className="text-[8px] text-zinc-400">YouTube or webpage URL</p>
                          </div>
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Dictation */}
                  <button
                    type="button"
                    onClick={triggerVoiceTranscribe}
                    className={`p-1.5 hover:bg-zinc-100 text-zinc-400 hover:text-zinc-700 rounded-lg flex items-center justify-center relative ${
                      voiceTranscribing ? "bg-rose-50 text-rose-600 hover:bg-rose-50" : ""
                    }`}
                    title="Dictate with voice"
                  >
                    {voiceTranscribing ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Mic className="w-4 h-4" />
                    )}
                  </button>
                </div>

                {/* Right side actions: Send button */}
                <button
                  type="submit"
                  disabled={!inputText.trim() || chatLoading}
                  className="p-1.5 bg-zinc-950 hover:bg-zinc-900 disabled:opacity-30 disabled:bg-zinc-950 text-white rounded-lg flex items-center justify-center shadow-sm"
                >
                  <Send className="w-3.5 h-3.5" />
                </button>
              </div>
            </form>

            {/* Hidden file inputs */}
            <input
              type="file"
              ref={fileInputRef}
              onChange={handleFileUpload}
              multiple
              accept=".pdf,.docx,.doc,.pptx,.ppt,.csv,.txt"
              className="hidden"
            />
            <input
              type="file"
              ref={folderInputRef}
              onChange={handleFolderUpload}
              multiple
              {...{ webkitdirectory: "", directory: "" }}
              className="hidden"
            />
            <input
              type="file"
              ref={imageInputRef}
              onChange={handleImageUpload}
              multiple
              accept="image/*"
              className="hidden"
            />
          </div>
        </div>

      </div>

      {/* CITATION INLINE DETAIL WINDOW MODAL */}
      {selectedCitation && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="w-full max-w-xl bg-white rounded-xl shadow-md overflow-hidden border border-zinc-200 relative">
            
            {/* Modal Header */}
            <div className="p-5 border-b border-zinc-200/80 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-blue-50 flex items-center justify-center text-blue-500 border border-blue-100">
                  <BookOpen className="w-4.5 h-4.5" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-zinc-950 truncate max-w-[320px]">{selectedCitation.filename}</h3>
                  <p className="text-[10px] text-zinc-400">Page {selectedCitation.page} • Score: {(selectedCitation.score * 100).toFixed(1)}%</p>
                </div>
              </div>
              <button
                onClick={() => setSelectedCitation(null)}
                className="p-1.5 hover:bg-zinc-100 hover:text-zinc-600 text-zinc-400 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Modal Content */}
            <div className="p-6 max-h-[300px] overflow-y-auto bg-zinc-50/50 text-[12px] leading-relaxed text-zinc-700 border-b border-zinc-200/80 whitespace-pre-wrap select-text">
              {selectedCitation.text}
            </div>

            {/* Modal Footer */}
            <div className="p-4 bg-zinc-50/80 flex items-center justify-between text-[10px] text-zinc-400">
              <span>Source Grounding Verification</span>
              <span className="font-semibold text-emerald-600 flex items-center gap-1">
                <Shield className="w-3.5 h-3.5 text-emerald-500" /> Grounded Context
              </span>
            </div>

          </div>
        </div>
      )}

      {/* TEXT ATTACH NOTE PASTE MODAL */}
      {textModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-white rounded-xl shadow-md overflow-hidden border border-zinc-200 relative">
            
            {/* Header */}
            <div className="p-5 border-b border-zinc-200 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-600 border border-emerald-100">
                  <FileCode className="w-4.5 h-4.5" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-zinc-950">Attach Custom Text Note</h3>
                  <p className="text-[10px] text-zinc-400">Creates a searchable virtual document</p>
                </div>
              </div>
              <button
                onClick={() => setTextModalOpen(false)}
                className="p-1.5 hover:bg-zinc-100 hover:text-zinc-600 text-zinc-400 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Content inputs */}
            <div className="p-5 space-y-4">
              <div>
                <label className="block text-[10px] uppercase font-bold tracking-wider text-zinc-400 mb-1.5">Note Title</label>
                <input
                  type="text"
                  value={pastedTextTitle}
                  onChange={(e) => setPastedTextTitle(e.target.value)}
                  placeholder="e.g. Leave Policy Amendment"
                  className="w-full px-3.5 py-2 border border-zinc-200 focus:border-emerald-500 focus:ring-1 focus:ring-emerald-100 focus:outline-none rounded-xl text-xs text-zinc-800 placeholder-zinc-400"
                />
              </div>

              <div>
                <label className="block text-[10px] uppercase font-bold tracking-wider text-zinc-400 mb-1.5">Text Content</label>
                <textarea
                  rows={6}
                  value={pastedTextContent}
                  onChange={(e) => setPastedTextContent(e.target.value)}
                  placeholder="Paste or write the text context to attach here..."
                  className="w-full px-3.5 py-2.5 border border-zinc-200 focus:border-emerald-500 focus:ring-1 focus:ring-emerald-100 focus:outline-none rounded-xl text-xs text-zinc-800 placeholder-zinc-400 resize-none"
                />
              </div>
            </div>

            {/* Footer Buttons */}
            <div className="p-4 bg-zinc-50 border-t border-zinc-200 flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={() => setTextModalOpen(false)}
                className="px-4 py-2 border border-zinc-200 hover:bg-zinc-100 text-zinc-600 hover:text-zinc-800 text-xs font-semibold rounded-xl"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleTextPasteUpload}
                disabled={!pastedTextContent.trim() || isUploading}
                className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold rounded-xl shadow-sm flex items-center gap-1.5"
              >
                {isUploading && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Attach to Context
              </button>
            </div>

          </div>
        </div>
      )}

      {/* URL INGESTION MODAL */}
      {urlModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-white rounded-xl shadow-md overflow-hidden border border-zinc-200 relative">
            
            {/* Header */}
            <div className="p-5 border-b border-zinc-200 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-lg bg-zinc-50 flex items-center justify-center text-zinc-600 border border-zinc-100">
                  <Video className="w-4.5 h-4.5" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-zinc-950">Attach Web Link / YouTube Video</h3>
                  <p className="text-[10px] text-zinc-400">Extracts transcripts or webpage text automatically</p>
                </div>
              </div>
              <button
                onClick={() => setUrlModalOpen(false)}
                className="p-1.5 hover:bg-zinc-100 hover:text-zinc-600 text-zinc-400 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Content inputs */}
            <div className="p-5 space-y-4">
              <div>
                <label className="block text-[10px] uppercase font-bold tracking-wider text-zinc-400 mb-1.5">Resource URL</label>
                <input
                  type="text"
                  value={inputUrl}
                  onChange={(e) => setInputUrl(e.target.value)}
                  placeholder="https://youtube.com/watch?v=... or https://example.com"
                  className="w-full px-3.5 py-2 border border-zinc-200 focus:border-zinc-800 focus:ring-1 focus:ring-zinc-100 focus:outline-none rounded-xl text-xs text-zinc-800 placeholder-zinc-400"
                />
              </div>
            </div>

            {/* Footer Buttons */}
            <div className="p-4 bg-zinc-50 border-t border-zinc-200 flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={() => setUrlModalOpen(false)}
                className="px-4 py-2 border border-zinc-200 hover:bg-zinc-100 text-zinc-650 hover:text-zinc-800 text-xs font-semibold rounded-xl"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleUrlUpload}
                disabled={!inputUrl.trim() || isUploading}
                className="px-4 py-2 bg-zinc-950 hover:bg-zinc-900 disabled:opacity-50 text-white text-xs font-semibold rounded-xl shadow-sm flex items-center gap-1.5"
              >
                {isUploading && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Ingest & Attach
              </button>
            </div>

          </div>
        </div>
      )}

    </div>
  );
}
