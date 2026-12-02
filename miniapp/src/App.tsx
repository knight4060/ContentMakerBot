import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, ArrowDownToLine, ArrowUpRight, Check, ChevronRight, CircleHelp,
  Clapperboard, Clock3, FileVideo2, Film, Hash, Instagram, LayoutDashboard, LockKeyhole,
  MessageCircle, MessageSquareText, Music2, PanelTop, Send, Settings2, ShieldCheck,
  Sparkles, UploadCloud, WandSparkles, X, Youtube
} from "lucide-react";

type Section = "home" | "analysis" | "seo" | "content" | "generator" | "advisor";
type Session = { user: { id: number; first_name: string; username?: string; photo_url?: string }; plan: string; expires_at?: string; advisor_allowed: boolean; advisor_remaining_seconds?: number };
type MessageItem = { role: "user" | "assistant"; text: string };\ntype GeneratedPlatformContent = { title: string; description: string; hashtags: string[]; keywords: string[] };
const API = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

async function api<T>(path: string, initData: string, options: RequestInit = {}): Promise<T> {
  if (!API) throw new Error("Backend manzili hali sozlanmagan.");
  const headers = new Headers(options.headers);
  headers.set("Authorization", `tma ${initData}`);
  if (!(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API}${path}`, { ...options, headers });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || body.message || "So‘rov bajarilmadi.");
  return body as T;
}

function Mark() {
  return <div className="brand-mark" aria-hidden="true"><svg viewBox="0 0 44 44"><path d="M22 4 7 17h9L5 29h13L9 40l13-7 13 7-9-11h13L28 17h9L22 4Z" /><path d="M22 13v23M16 23l6 4 6-4" /></svg></div>;
}
function Snow() {
  return <div className="snow-layer" aria-hidden="true">{Array.from({length:18},(_,i)=><i key={i} style={{left:`${(i*37+7)%100}%`,animationDelay:`${(i%7)*-1.8}s`,animationDuration:`${12+(i%6)*3}s`,opacity:.18+(i%4)*.1}} />)}</div>;
}
function IconTile({children, tone="green"}:{children:React.ReactNode;tone?:string}) { return <span className={`icon-tile ${tone}`}>{children}</span>; }
function PlatformIcon({platform}:{platform:string}) {
  if(platform==="instagram") return <Instagram aria-hidden="true"/>;
  if(platform==="youtube") return <Youtube aria-hidden="true"/>;
  if(platform==="tiktok") return <Music2 aria-hidden="true"/>;
  return <span className="pinterest-mark" aria-hidden="true">P</span>;
}

export default function App() {
  const tg = window.Telegram?.WebApp;
  const initData = tg?.initData || "";
  const [section,setSection] = useState<Section>("home");
  const [introStage,setIntroStage] = useState<"loading"|"language"|"app">("loading");
  const [language,setLanguage] = useState<"uz"|"en"|"ru">(()=>{const saved=window.localStorage.getItem("cm-language");return saved==="en"||saved==="ru"?saved:"uz";});
  const [advisorActive,setAdvisorActive] = useState(false);
  const [session,setSession] = useState<Session|null>(null);
  const [authState,setAuthState] = useState<"loading"|"ready"|"preview"|"error">("loading");
  const [authError,setAuthError] = useState("");
  const [video,setVideo] = useState<File|null>(null);
  const [analysis,setAnalysis] = useState("");
  const [seoTopic,setSeoTopic] = useState("");
  const [platform,setPlatform] = useState("instagram");
  const [seoLanguage,setSeoLanguage] = useState("uz");
  const [seoResult,setSeoResult] = useState("");
  const [contentTopic,setContentTopic] = useState("");
  const [contentPlatform,setContentPlatform] = useState("instagram");
  const [contentLanguage,setContentLanguage] = useState("uz");
  const [contentResult,setContentResult] = useState<{caption:string;hashtags:string}|null>(null);\n  const [generatorVideo,setGeneratorVideo] = useState<File|null>(null);\n  const [generatorPlatforms,setGeneratorPlatforms] = useState<string[]>(["youtube","instagram","tiktok","facebook","pinterest"]);\n  const [generatorResults,setGeneratorResults] = useState<Record<string,GeneratedPlatformContent>|null>(null);
  const [advisorInput,setAdvisorInput] = useState("");
  const [messages,setMessages] = useState<MessageItem[]>([]);
  const [advisorExpiresAt,setAdvisorExpiresAt] = useState<number|null>(null);
  const [advisorSecondsLeft,setAdvisorSecondsLeft] = useState(0);
  const [advisorDailyRemaining,setAdvisorDailyRemaining] = useState(15*60);
  const [advisorStarting,setAdvisorStarting] = useState(false);
  const [busy,setBusy] = useState(false);
  const [notice,setNotice] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);\n  const generatorFileRef = useRef<HTMLInputElement>(null);
  const chatEnd = useRef<HTMLDivElement>(null);
  const firstName = session?.user.first_name || tg?.initDataUnsafe?.user?.first_name || "Creator";
  const plan = session?.plan || "Tekshirilmoqda";

  useEffect(()=>{const splashTimer=window.setTimeout(()=>setIntroStage("language"),5000);return ()=>window.clearTimeout(splashTimer);},[]);
  useEffect(()=>{window.localStorage.setItem("cm-language",language);},[language]);
  useEffect(()=>{
    if (!tg) { setAuthState("preview"); return; }
    tg.ready(); tg.expand();
    tg.setHeaderColor("#071b18"); tg.setBackgroundColor("#071b18");
    if (!initData) { setAuthState("error"); setAuthError("Telegram autentifikatsiya ma’lumoti topilmadi. Ilovani bot ichidan oching."); return; }
    api<Session>("/api/telegram/auth",initData,{method:"POST",body:JSON.stringify({})})
      .then(data=>{setSession(data);setAdvisorDailyRemaining(Math.max(0,data.advisor_remaining_seconds??15*60));setAuthState("ready");})
      .catch(error=>{setAuthState("error");setAuthError(error instanceof Error?error.message:"Telegram orqali kirish amalga oshmadi.");});
  },[]);
  useEffect(()=>{chatEnd.current?.scrollIntoView({behavior:"smooth"});},[messages]);
  const greeting = useMemo(()=>new Date().getHours()<12?"Xayrli tong":new Date().getHours()<18?"Xayrli kun":"Xayrli kech",[]);
  const notify=(text:string)=>{setNotice(text);window.setTimeout(()=>setNotice(""),3600);};
  async function startAdvisorSession() {
    if(!session?.advisor_allowed || !initData || advisorStarting) return;
    setAdvisorStarting(true);
    setMessages([]);
    try {
      const data=await api<{expires_at:number|null;duration_seconds:number;remaining_seconds:number;is_active:boolean}>("/api/advisor/start",initData,{method:"POST",body:JSON.stringify({})});
      setAdvisorDailyRemaining(Math.max(0,data.remaining_seconds));
      if(!data.is_active||!data.expires_at||data.remaining_seconds<=0) {
        notify("Bugungi 15 daqiqalik AI suhbat limitingiz tugadi. Ertaga qayta urinib ko‘ring.");
        setAdvisorActive(false);
        return;
      }
      setAdvisorExpiresAt(data.expires_at*1000);
      setAdvisorSecondsLeft(Math.max(0,data.duration_seconds));
      setAdvisorActive(true);
    } catch(e) {
      notify(e instanceof Error?e.message:"AI suhbatni boshlashda xatolik.");
      setAdvisorActive(false);
      setSection("advisor");
    } finally { setAdvisorStarting(false); }
  }
  const switchTo=(next:Section)=>{
    tg?.HapticFeedback?.impactOccurred("light");
    setNotice("");
    if(next==="advisor") {
      if(!session?.advisor_allowed) { notify("AI bilan suhbat faqat faol Creator yoki Ultimate obunachilari uchun."); return; }
      setSection(next);
      return;
    }
    setSection(next);
  };
  useEffect(()=>{
    if(!advisorExpiresAt) return;
    const update=()=>setAdvisorSecondsLeft(Math.max(0,Math.ceil((advisorExpiresAt-Date.now())/1000)));
    update();
    const timer=window.setInterval(update,1000);
    return ()=>window.clearInterval(timer);
  },[advisorExpiresAt]);
  const advisorExpired=advisorActive && advisorExpiresAt!==null && advisorSecondsLeft<=0;
  const advisorTimeLabel=`${String(Math.floor(advisorSecondsLeft/60)).padStart(2,"0")}:${String(advisorSecondsLeft%60).padStart(2,"0")}`;
  const advisorDailyLabel=`${String(Math.floor(advisorDailyRemaining/60)).padStart(2,"0")}:${String(advisorDailyRemaining%60).padStart(2,"0")}`;

  async function runAnalysis() {
    if(!video) { notify("Avval video faylini tanlang."); return; }
    if(!initData) { notify("Tahlil uchun Telegram ichidan kirish kerak."); return; }
    const form=new FormData();form.append("video",video);form.append("language",language);
    setBusy(true);setAnalysis("");
    try { const data=await api<{result:string}>("/api/video/analyze",initData,{method:"POST",body:form});setAnalysis(data.result); }
    catch(e){notify(e instanceof Error?e.message:"Video tahlilida xatolik.");}
    finally{setBusy(false);}
  }
  async function runSeo() {
    if(!seoTopic.trim()) { notify("Video mavzusini kiriting.");return; }
    if(!initData) {notify("SEO yaratish uchun Telegram ichidan kirish kerak.");return;}
    setBusy(true);setSeoResult("");
    try {const data=await api<{result:string}>("/api/seo/generate",initData,{method:"POST",body:JSON.stringify({topic:seoTopic,platform,language:seoLanguage})});setSeoResult(data.result);}
    catch(e){notify(e instanceof Error?e.message:"SEO yaratishda xatolik.");}
    finally{setBusy(false);}
  }
  async function runHashtagDescription() {
    if(!contentTopic.trim()) { notify("Kontent mavzusini kiriting."); return; }
    if(!initData) { notify("Kontent yaratish uchun Telegram ichidan kirish kerak."); return; }
    setBusy(true); setContentResult(null);
    try {
      const data=await api<{caption:string;hashtags:string}>("/api/content/generate",initData,{method:"POST",body:JSON.stringify({topic:contentTopic,platform:contentPlatform,language:contentLanguage})});
      setContentResult(data);
    } catch(e) { notify(e instanceof Error?e.message:"Hashtag va description yaratishda xatolik."); }
    finally { setBusy(false); }
  }

  async function runVideoContentGenerator() {
    if(!generatorVideo) { notify("Avval video faylini tanlang."); return; }
    if(generatorPlatforms.length===0) { notify("Kamida bitta platformani tanlang."); return; }
    if(!initData) { notify("AI Content Generator uchun Telegram ichidan kirish kerak."); return; }
    const form=new FormData();
    form.append("video",generatorVideo);
    form.append("platforms",JSON.stringify(generatorPlatforms));
    form.append("language",language);
    setBusy(true);setGeneratorResults(null);
    try {
      const data=await api<{results:Record<string,GeneratedPlatformContent>}>("/api/content/generate-from-video",initData,{method:"POST",body:form});
      setGeneratorResults(data.results);
    } catch(e) { notify(e instanceof Error?e.message:"AI Content Generator’da xatolik."); }
    finally { setBusy(false); }
  }
\n  async function stopAdvisorSession() {
    try {
      const data=await api<{ok:boolean;remaining_seconds:number}>("/api/advisor/stop",initData,{method:"POST",body:JSON.stringify({})});
      setAdvisorDailyRemaining(Math.max(0,data.remaining_seconds));
      setAdvisorActive(false);setAdvisorExpiresAt(null);setAdvisorSecondsLeft(0);setAdvisorInput("");setMessages([]);
    } catch(e) { notify(e instanceof Error?e.message:"Suhbatni to‘xtatishda xatolik."); }
  }

  async function sendAdvisor() {
    const text=advisorInput.trim();if(!text||busy)return;
    if(!advisorExpiresAt || Date.now()>=advisorExpiresAt) { setAdvisorSecondsLeft(0); setAdvisorDailyRemaining(0); notify("Bugungi AI suhbat limitingiz tugadi. Ertaga qayta urinib ko‘ring."); return; }
    setMessages(prev=>[...prev,{role:"user",text}]);setAdvisorInput("");setBusy(true);
    try {const data=await api<{reply:string}>("/api/advisor/chat",initData,{method:"POST",body:JSON.stringify({message:text})});setMessages(prev=>[...prev,{role:"assistant",text:data.reply}]);}
    catch(e){const errorText=e instanceof Error?e.message:"Javob olishda xatolik."; if(errorText.includes("15 daqiqalik")||errorText.includes("vaqti tugadi")){setAdvisorSecondsLeft(0);setAdvisorDailyRemaining(0);} setMessages(prev=>[...prev,{role:"assistant",text:errorText}]);}
    finally{setBusy(false);}
  }

  if(introStage==="loading") return <div className="intro-screen"><div className="intro-brand"><Mark/><span>CONTENT<span>MAKER</span><small>CREATOR STUDIO</small></span></div><div className="intro-center"><div className="intro-loader"><span/><span/><span/></div><h1>CONTENTMAKER</h1><p>CREATIVE WORKSPACE</p><div className="intro-progress"><i/></div><small>Studio tayyorlanmoqda · 5 SEC</small></div><div className="intro-bottom">BUILT FOR CREATORS</div></div>;
  if(introStage==="language") return <div className="intro-screen language-screen"><div className="intro-brand"><Mark/><span>CONTENT<span>MAKER</span><small>CREATOR STUDIO</small></span></div><div className="language-panel"><span className="eyebrow">WELCOME / LANGUAGE</span><h1>Choose your <em>language</em></h1><p>Ilova tilini tanlang. You can change it later.</p><div className="language-choices"><button className={language==="uz"?"chosen":""} onClick={()=>setLanguage("uz")}>O‘zbekcha <small>UZ</small></button><button className={language==="en"?"chosen":""} onClick={()=>setLanguage("en")}>English <small>EN</small></button><button className={language==="ru"?"chosen":""} onClick={()=>setLanguage("ru")}>Русский <small>RU</small></button></div><button className="primary-button language-continue" onClick={()=>setIntroStage("app")}>{language==="ru"?"Продолжить":language==="en"?"Continue":"Davom etish"}<ArrowUpRight size={17}/></button></div><div className="intro-bottom">CONTENTMAKER STUDIO · 2026</div></div>;

  return <div className="app-shell">
    <header className="topbar">
      <div className="brand"><Mark/><span>CONTENT<span className="brand-light">MAKER</span><small>CREATOR STUDIO</small></span></div>
      <div className="top-actions"><span className={`connection-dot ${authState}`}></span><span className="connection-label">{authState==="ready"?"Telegram ulandi":authState==="preview"?"Preview":authState==="loading"?"Ulanmoqda":"Tekshirish kerak"}</span><button className="avatar" aria-label="Telegram profili" onClick={()=>notify("Telegram profilingiz bilan kirish boshqariladi.")}>{(session?.user.photo_url || tg?.initDataUnsafe?.user?.photo_url)?<img src={session?.user.photo_url || tg?.initDataUnsafe?.user?.photo_url} alt="" referrerPolicy="no-referrer"/>:firstName.slice(0,1).toUpperCase()}</button></div>
    </header>

    <main className="main-wrap">
      <aside className="sidebar">
        <div className="side-label">WORKSPACE</div>
        <button className={section==="home"?"nav-item active":"nav-item"} onClick={()=>switchTo("home")}><LayoutDashboard/> <span>Bosh sahifa</span></button>
        <div className="side-label tools-label">AI TOOLS</div>
        <button className={section==="analysis"?"nav-item active":"nav-item"} onClick={()=>switchTo("analysis")}><Clapperboard/><span>Video tahlili</span></button>
        <button className={section==="seo"?"nav-item active":"nav-item"} onClick={()=>switchTo("seo")}><Hash/><span>SEO Studio</span></button>
        <button className={section==="content"?"nav-item active":"nav-item"} onClick={()=>switchTo("content")}><Sparkles/><span>Hashtag + Description</span></button>\n        <button className={section==="generator"?"nav-item active":"nav-item"} onClick={()=>switchTo("generator")}><WandSparkles/><span>AI Content Generator</span><span className="new-tag">NEW</span></button>
        {session?.advisor_allowed&&<button className={section==="advisor"?"nav-item active":"nav-item"} onClick={()=>switchTo("advisor")}><MessageCircle/><span>AI bilan suhbat</span><span className="new-tag">NEW</span></button>}
        <div className="sidebar-bottom"><div className="winter-card"><div className="winter-orbit"><svg viewBox="0 0 80 80"><path d="M40 8 17 29h14L12 47h19L20 69l20-11 20 11-11-22h19L49 29h14L40 8Z" /></svg></div><span className="winter-kicker">CREATOR WORKSPACE</span><strong>Yangi g‘oyalar.<br/>Kuchli natijalar.</strong><span className="winter-line"></span><small>Barcha ijodiy vositalar bir joyda.</small></div><button className="help-link" onClick={()=>notify("Yordam bo‘limi keyingi bosqichda ulanadi.")}><CircleHelp/> Yordam markazi</button></div>
      </aside>

      <section className="content">
        <div className="mobile-eyebrow">CONTENTMAKER STUDIO</div>
        {section==="home"&&<div className="home-view">
          <div className="hero">
            <div className="hero-copy"><div className="eyebrow"><span className="eyebrow-line"></span> WINTER CREATOR EDITION</div><h1>{greeting},<br/><em>{firstName}.</em></h1><p>G‘oyangizni kuchli kontentga aylantiring. Tahlil qiling, optimallashtiring va keyingi qadamingizni aniqlang.</p><button className="primary-button" onClick={()=>switchTo("analysis")}>Ishni boshlash <ArrowUpRight size={17}/></button></div>
            <div className="hero-art">
              <div className="holiday-emblem"><img src="https://d2ol7oe51mr4n9.cloudfront.net/user_3JvBCji0amMZZbq7IH0yWfMR8gE/7113c08d-6b4a-4004-9c9d-0461ac33ad7f.png" alt="ContentMaker winter emblem" /></div>
            </div>
            <div className="hero-index">CM — 2026 <span>·</span> STUDIO</div>
          </div>
          <div className="section-heading"><div><span className="eyebrow muted">YOUR WORKSPACE</span><h2>Ijodiy vositalar</h2></div><span className="section-note">Barcha kerakli vositalar bir joyda</span></div>
          <div className="tool-grid">
            <button className="tool-card analysis-card" onClick={()=>switchTo("analysis")}><div className="tool-card-top"><IconTile><FileVideo2/></IconTile><span className="card-arrow"><ArrowUpRight/></span></div><span className="card-kicker">01 / ANALYZE</span><strong>AI Video tahlili</strong><p>Videongizning hook, montaj va auditoriyaga mosligini baholang.</p><span className="card-link">Tahlilni boshlash <ChevronRight/></span></button>
            <button className="tool-card seo-card" onClick={()=>switchTo("seo")}><div className="tool-card-top"><IconTile tone="silver"><Hash/></IconTile><span className="card-arrow"><ArrowUpRight/></span></div><span className="card-kicker">02 / OPTIMIZE</span><strong>SEO Studio</strong><p>Platformangiz uchun sarlavha, tavsif va qidiruv kalitlarini yarating.</p><span className="card-link">SEO yaratish <ChevronRight/></span></button>
            <button className="tool-card content-card" onClick={()=>switchTo("content")}><div className="tool-card-top"><IconTile tone="gold"><Sparkles/></IconTile><span className="card-arrow"><ArrowUpRight/></span></div><span className="card-kicker">03 / CREATE</span><strong>Hashtag + Description</strong><p>Videongiz uchun qisqa description va mos hashtaglar yarating.</p><span className="card-link">Kontent yaratish <ChevronRight/></span></button>\n            <button className="tool-card generator-card" onClick={()=>switchTo("generator")}><div className="tool-card-top"><IconTile tone="gold"><WandSparkles/></IconTile><span className="card-arrow"><ArrowUpRight/></span></div><span className="card-kicker">04 / MULTI-PLATFORM</span><strong>AI Content Generator</strong><p>Bitta videodan 5 platforma uchun sarlavha, tavsif va hashtaglar yarating.</p><span className="card-link">Generatorni ochish <ChevronRight/></span></button>
            {session?.advisor_allowed&&<button className="tool-card advisor-card" onClick={()=>switchTo("advisor")}><div className="tool-card-top"><IconTile tone="gold"><MessageSquareText/></IconTile><span className="card-arrow"><ArrowUpRight/></span></div><span className="card-kicker">03 / CONSULT</span><strong>ContentMaker AI</strong><p>Rekomendatsiya va hashtag strategiyasi bo‘yicha maslahat oling.</p><span className="card-link">Suhbatni ochish <ChevronRight/></span></button>}
          </div>
          <div className="bottom-note"><ShieldCheck size={15}/> Telegram hisobingiz va obunangiz bilan xavfsiz ishlaydi.</div>
        </div>}

        {section==="analysis"&&<div className="work-view">
          <div className="page-heading"><span className="eyebrow muted">01 / VIDEO INTELLIGENCE</span><h1>AI Video <em>tahlili</em></h1><p>Videoni yuklang. ContentMaker uning kuchli va yaxshilash kerak bo‘lgan jihatlarini aniqlaydi.</p></div>
          <div className="workspace-card">
            <div className="card-title"><div><span className="eyebrow muted">UPLOAD YOUR VIDEO</span><h3>Video faylini tanlang</h3></div><span className="step-number">01</span></div>
            <button className={video?"upload-zone selected":"upload-zone"} onClick={()=>fileRef.current?.click()}><input ref={fileRef} type="file" accept="video/mp4,video/quicktime,video/webm" hidden onChange={e=>setVideo(e.target.files?.[0]||null)}/><span className="upload-icon"><UploadCloud/></span><strong>{video?video.name:"Videoni shu yerga yuklang"}</strong><span>{video?`${(video.size/1024/1024).toFixed(1)} MB · Tanlandi`:"MP4, MOV yoki WEBM · 20 MB gacha"}</span><span className="browse-button">Fayl tanlash</span></button>
            <div className="form-footer"><span><LockKeyhole size={14}/> Fayl faqat tahlil uchun ishlatiladi.</span><button className="primary-button" disabled={!video||busy} onClick={runAnalysis}>{busy?"Tahlil qilinmoqda...":"Tahlil qilish"} <ArrowUpRight size={17}/></button></div>
          </div>
          {analysis&&<div className="result-card"><div className="result-head"><span className="eyebrow muted">ANALYSIS RESULT</span><span className="result-status"><Check size={14}/> Tayyor</span></div><pre>{analysis}</pre><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(analysis)}>Natijani nusxalash <ArrowDownToLine size={15}/></button></div>}
        </div>}

        {section==="seo"&&<div className="work-view">
          <div className="page-heading"><span className="eyebrow muted">02 / SEARCH OPTIMIZATION</span><h1>SEO <em>Studio</em></h1><p>Platformani tanlang va video mavzusini kiriting. Sizga tayyor SEO matnini yaratamiz.</p></div>
          <div className="workspace-card">
            <div className="card-title"><div><span className="eyebrow muted">01 — PLATFORM</span><h3>Qayerga joylaysiz?</h3></div><span className="step-number">01</span></div>
            <div className="platform-grid">{[["instagram","Instagram"],["youtube","YouTube"],["tiktok","TikTok"],["pinterest","Pinterest"]].map(([id,label])=><button key={id} className={platform===id?"platform-option chosen":"platform-option"} onClick={()=>setPlatform(id)}><span className="platform-brand-icon"><PlatformIcon platform={id}/></span>{label}{platform===id&&<Check size={15}/>}</button>)}</div>
            <div className="field-block"><label htmlFor="seo-topic">02 — VIDEO MAVZUSI</label><textarea id="seo-topic" value={seoTopic} onChange={e=>setSeoTopic(e.target.value)} placeholder="Masalan: Minecraft uchun eng yaxshi PvP texture pack..." rows={4}/><div className="field-meta"><span>Qisqacha va aniq yozing</span><span>{seoTopic.length}/2000</span></div></div>
            <div className="field-block language-field"><label htmlFor="seo-language">03 — NATIJA TILI</label><select id="seo-language" value={seoLanguage} onChange={e=>setSeoLanguage(e.target.value)}><option value="uz">O‘zbekcha</option><option value="en">English</option><option value="ru">Русский</option></select></div>
            <div className="form-footer"><span><Sparkles size={14}/> Platformaga mos optimallashtirilgan natija</span><button className="primary-button" disabled={!seoTopic.trim()||busy} onClick={runSeo}>{busy?"Yaratilmoqda...":"SEO yaratish"} <ArrowUpRight size={17}/></button></div>
          </div>
          {seoResult&&<div className="result-card"><div className="result-head"><span className="eyebrow muted">SEO RESULT</span><span className="result-status"><Check size={14}/> Tayyor</span></div><pre>{seoResult}</pre><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(seoResult)}>Nusxalash <ArrowDownToLine size={15}/></button></div>}
        </div>}

        {section==="content"&&<div className="work-view">
          <div className="page-heading"><span className="eyebrow muted">03 / SOCIAL CONTENT</span><h1>Hashtag + <em>Description</em></h1><p>Kontent mavzusini kiriting. Platformangizga mos description va 5 ta hashtag tayyorlaymiz.</p></div>
          <div className="workspace-card">
            <div className="card-title"><div><span className="eyebrow muted">01 — PLATFORM</span><h3>Platformani tanlang</h3></div><span className="step-number">01</span></div>
            <div className="platform-grid content-platform-grid">{[["instagram","Instagram"],["youtube","YouTube"],["tiktok","TikTok"]].map(([id,label])=><button key={id} className={contentPlatform===id?"platform-option chosen":"platform-option"} onClick={()=>setContentPlatform(id)}><span className="platform-brand-icon"><PlatformIcon platform={id}/></span>{label}{contentPlatform===id&&<Check size={15}/>}</button>)}</div>
            <div className="field-block"><label htmlFor="content-topic">02 — KONTENT MAVZUSI</label><textarea id="content-topic" value={contentTopic} onChange={e=>setContentTopic(e.target.value)} placeholder="Masalan: Minecraft 1.21 uchun eng yaxshi PvP texture pack..." rows={4} maxLength={2000}/><div className="field-meta"><span>Video yoki postingiz haqida yozing</span><span>{contentTopic.length}/2000</span></div></div>
            <div className="field-block language-field"><label htmlFor="content-language">03 — NATIJA TILI</label><select id="content-language" value={contentLanguage} onChange={e=>setContentLanguage(e.target.value)}><option value="uz">O‘zbekcha</option><option value="en">English</option><option value="ru">Русский</option></select></div>
            <div className="form-footer"><span><Sparkles size={14}/> Description + aynan 5 ta hashtag</span><button className="primary-button" disabled={!contentTopic.trim()||busy} onClick={runHashtagDescription}>{busy?"Yaratilmoqda...":"Yaratish"} <ArrowUpRight size={17}/></button></div>
          </div>
          {contentResult&&<div className="result-card"><div className="result-head"><span className="eyebrow muted">GENERATED CONTENT</span><span className="result-status"><Check size={14}/> Tayyor</span></div><div className="generated-part"><span className="eyebrow muted">DESCRIPTION</span><p>{contentResult.caption}</p><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(contentResult.caption)}>Description nusxalash <ArrowDownToLine size={15}/></button></div><div className="generated-part"><span className="eyebrow muted">HASHTAGS</span><p className="hashtag-output">{contentResult.hashtags}</p><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(contentResult.hashtags)}>Hashtaglarni nusxalash <ArrowDownToLine size={15}/></button></div><button className="secondary-button copy-all" onClick={()=>navigator.clipboard.writeText(contentResult.caption+"\n\n"+contentResult.hashtags)}>Hammasini nusxalash <ArrowDownToLine size={15}/></button></div>}
        </div>}


        {section==="generator"&&<div className="work-view generator-view">
          <div className="page-heading"><span className="eyebrow muted">04 / MULTI-PLATFORM CONTENT</span><h1>AI Content <em>Generator</em></h1><p>Videongizni yuklang. AI uni tahlil qilib, tanlangan platformalar uchun alohida kontent tayyorlaydi.</p></div>
          <div className="workspace-card">
            <div className="card-title"><div><span className="eyebrow muted">01 — VIDEO UPLOAD</span><h3>Video faylini tanlang</h3></div><span className="step-number">01</span></div>
            <button className={generatorVideo?"upload-zone selected":"upload-zone"} onClick={()=>generatorFileRef.current?.click()}>
              <input ref={generatorFileRef} type="file" accept="video/mp4,video/quicktime,video/webm" hidden onChange={e=>setGeneratorVideo(e.target.files?.[0]||null)}/>
              <span className="upload-icon"><UploadCloud/></span><strong>{generatorVideo?generatorVideo.name:"Videoni shu yerga yuklang"}</strong>
              <span>{generatorVideo?((generatorVideo.size/1024/1024).toFixed(1)+" MB · Tanlandi"):"MP4, MOV yoki WEBM · 20 MB gacha"}</span><span className="browse-button">Fayl tanlash</span>
            </button>
            <div className="card-title generator-platform-title"><div><span className="eyebrow muted">02 — PLATFORMS</span><h3>Qaysi platformalar uchun?</h3></div><span className="step-number">02</span></div>
            <div className="platform-grid generator-platform-grid">
              {[[ "youtube","YouTube" ],[ "instagram","Instagram" ],[ "tiktok","TikTok" ],[ "facebook","Facebook" ],[ "pinterest","Pinterest" ]].map(([id,label])=><button key={id} className={generatorPlatforms.includes(id)?"platform-option chosen":"platform-option"} onClick={()=>setGeneratorPlatforms(current=>current.includes(id)?current.filter(item=>item!==id):[...current,id])}><span className="platform-brand-icon"><PlatformIcon platform={id}/></span>{label}{generatorPlatforms.includes(id)&&<Check size={15}/>}</button>)}
            </div>
            <div className="form-footer generator-footer"><span><ShieldCheck size={14}/> Barcha tanlangan platformalar uchun bitta AI limit sarflanadi.</span><button className="primary-button" disabled={!generatorVideo||!generatorPlatforms.length||busy} onClick={()=>void runVideoContentGenerator()}>{busy?"Video tahlil qilinmoqda...":"Kontent yaratish"} <ArrowUpRight size={17}/></button></div>
          </div>
          {generatorResults&&<div className="result-card generator-results"><div className="result-head"><span className="eyebrow muted">AI GENERATED CONTENT</span><span className="result-status"><Check size={14}/> Tayyor</span></div>
            {Object.entries(generatorResults).map(([id,result])=><div className="generated-platform-card" key={id}>
              <div className="generated-platform-heading"><strong>{({youtube:"YouTube",instagram:"Instagram",tiktok:"TikTok",facebook:"Facebook",pinterest:"Pinterest"} as Record<string,string>)[id]||id}</strong><span className="new-tag">READY</span></div>
              <div className="generated-part"><span className="eyebrow muted">TITLE / HOOK</span><p>{result.title}</p><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(result.title)}>Sarlavhani nusxalash <ArrowDownToLine size={15}/></button></div>
              <div className="generated-part"><span className="eyebrow muted">DESCRIPTION</span><p>{result.description}</p><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(result.description)}>Description nusxalash <ArrowDownToLine size={15}/></button></div>
              <div className="generated-part"><span className="eyebrow muted">HASHTAGS</span><p className="hashtag-output">{result.hashtags.join(" ")}</p><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(result.hashtags.join(" "))}>Hashtaglarni nusxalash <ArrowDownToLine size={15}/></button></div>
              <div className="generated-part"><span className="eyebrow muted">KEYWORDS</span><p>{result.keywords.join(", ")}</p><button className="secondary-button" onClick={()=>navigator.clipboard.writeText(result.keywords.join(", "))}>Kalit so‘zlarni nusxalash <ArrowDownToLine size={15}/></button></div>
              <button className="secondary-button copy-all" onClick={()=>navigator.clipboard.writeText(result.title+"\n\n"+result.description+"\n\n"+result.hashtags.join(" ")+"\n\n"+result.keywords.join(", "))}>Hammasini nusxalash <ArrowDownToLine size={15}/></button>
            </div>)}
          </div>}
        </div>}
\n        {section==="advisor"&&!advisorActive&&<div className="work-view advisor-view"><div className="page-heading"><span className="eyebrow muted">03 / CREATOR CONSULTING</span><h1>ContentMaker <em>AI</em></h1><p>Har kuni jami 15 daqiqa. To‘xtatib qayta boshlash qolgan vaqtni yangilamaydi.</p></div><div className="session-start-card"><div className="assistant-avatar"><WandSparkles/></div><h2>AI suhbatga tayyormisiz?</h2><p>Bugun qolgan vaqtingiz: <strong>{advisorDailyLabel}</strong></p><button className="primary-button" disabled={advisorStarting||advisorDailyRemaining<=0} onClick={()=>void startAdvisorSession()}>{advisorStarting?"Ulanmoqda...":advisorDailyRemaining<=0?"Kunlik limit tugadi":"Boshlash"}<ArrowUpRight size={17}/></button></div></div>}
        {section==="advisor"&&advisorActive&&<div className="work-view advisor-view">
          <div className="page-heading"><span className="eyebrow muted">03 / CREATOR CONSULTING</span><h1>ContentMaker <em>AI</em></h1><p>Kontentingizni o‘stirish strategiyasi haqida suhbatlashing.</p></div>
          <div className="chat-card"><div className="chat-header"><div className="assistant-avatar"><WandSparkles/></div><div><strong>ContentMaker AI</strong><span><i></i> Maslahat berishga tayyor</span></div><span className="chat-limit"><Clock3 size={14}/> {advisorTimeLabel}</span><button className="chat-stop-button" onClick={()=>void stopAdvisorSession()}>To‘xtatish <X size={13}/></button></div>
            <div className="chat-messages">{messages.length===0&&<div className="welcome-message"><span className="welcome-icon"><Sparkles/></span><h3>Salom, {firstName}.</h3><p>Men video kontentingizni tavsiyalarga chiqarish imkoniyatini oshirish va hashtag strategiyasini yaxshilash bo‘yicha yordam beraman. Nimadan boshlaymiz?</p><div className="suggestions">{["Videom uchun hookni qanday kuchaytiraman?","Qaysi hashtaglar mos keladi?","Auditoriyamni qanday aniqlayman?"].map(q=><button key={q} onClick={()=>setAdvisorInput(q)}>{q}<ArrowUpRight size={14}/></button>)}</div></div>}{messages.map((m,i)=><div key={i} className={`message-row ${m.role}`}><div className="message-bubble">{m.text}</div></div>)}{busy&&<div className="typing"><i></i><i></i><i></i></div>}<div ref={chatEnd}/></div>
            <form className="chat-input" onSubmit={e=>{e.preventDefault();sendAdvisor();}}><input value={advisorInput} onChange={e=>setAdvisorInput(e.target.value)} placeholder={advisorExpired?"Suhbat vaqti tugadi":"Savolingizni yozing..."} maxLength={2000} disabled={advisorExpired||advisorStarting}/><button disabled={!advisorInput.trim()||busy||advisorExpired||advisorStarting} aria-label="Yuborish"><Send size={17}/></button></form>
            <div className="chat-foot">{advisorStarting?"Suhbat boshlanmoqda...":advisorExpired?"Bugungi AI suhbat limitingiz tugadi. Ertaga qayta urinib ko‘ring.":"Kunlik limit: 15 daqiqa. To‘xtatish orqali sarflanmagan vaqtni saqlab qolasiz."}</div>
          </div>
        </div>}
      </section>
    </main>

    <nav className="mobile-nav"><button className={section==="home"?"active":""} onClick={()=>switchTo("home")}><LayoutDashboard/><span>Bosh sahifa</span></button><button className={section==="analysis"?"active":""} onClick={()=>switchTo("analysis")}><Clapperboard/><span>Tahlil</span></button><button className={section==="seo"?"active":""} onClick={()=>switchTo("seo")}><Hash/><span>SEO</span></button><button className={section==="content"?"active":""} onClick={()=>switchTo("content")}><Sparkles/><span>Hashtag</span></button><button className={section==="generator"?"active":""} onClick={()=>switchTo("generator")}><WandSparkles/><span>Generator</span></button>{session?.advisor_allowed&&<button className={section==="advisor"?"active":""} onClick={()=>switchTo("advisor")}><MessageCircle/><span>AI chat</span></button>}</nav>
    {authState==="error"&&<div className="auth-banner"><ShieldCheck size={17}/><span>{authError}</span></div>}
    {authState==="preview"&&<div className="preview-banner">PREVIEW MODE — Telegram bot ichida ishga tushiring</div>}
    {busy&&<div className="task-loading" role="status" aria-live="polite"><div className="task-spinner"/><strong>{section==="analysis"?"AI videoni tahlil qilmoqda...":section==="seo"?"SEO tayyorlanmoqda...":section==="content"?"Hashtag va description yaratilmoqda...":section==="generator"?"Video tahlil qilinib, 5 platforma uchun kontent yaratilmoqda...":"AI javob tayyorlamoqda..."}</strong><span>Iltimos, biroz kuting</span></div>}
    {notice&&<div className="toast"><span>{notice}</span><button onClick={()=>setNotice("")}><X size={14}/></button></div>}
    <footer className="footer"><span>CONTENTMAKER STUDIO</span><span>BUILT FOR CREATORS <i>·</i> 2026</span></footer>
  </div>;
}