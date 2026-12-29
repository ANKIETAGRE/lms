"use strict";
// Recover cached pre-React documents that load app.js without its runtime.
if(!document.getElementById("root")||!window.React||!window.ReactDOM){
  if(location.search!=="?ui=9")location.replace(location.pathname+"?ui=9");
  else document.body.textContent="Unable to load the LMS. Refresh this page to retry.";
}else{
const {createElement:h,useState:state,useEffect:effect}=React;
async function api(path,data){
  const options=data===undefined?{}:{method:"POST",headers:{"X-LMS-Client":"1"},body:data};
  if(data!==undefined && !(data instanceof FormData)){
    options.headers["Content-Type"]="application/json";
    options.body=JSON.stringify(data);
  }
  const r=await fetch("/api"+path,options);
  const d=await r.json();
  if(!r.ok)throw Object.assign(new Error(typeof d.detail==="string"?d.detail:d.detail?.[0]?.msg||"Request failed"),{status:r.status});
  return d;
}
const el=(tag,className,...children)=>h(tag,{className},...children);
const box=(...kids)=>el("section","panel",...kids);
const row=(...kids)=>el("div","row",...kids);
const title=text=>h("h2",null,text);
const link=(href,text,cls)=>h("a",{href:/^\/(teacher|student)\//.test(href)?href+"?ui=9":href,className:cls},text);
const btn=(text,onClick,className="outline")=>h("button",{type:"button",onClick,className},text);
const field=(label,name,type="text",props={})=>h("label",null,label,h(type==="textarea"?"textarea":"input",{name,required:true,...(type==="textarea"?{}:{type}),...props}));
const select=(label,name,choices)=>h("label",null,label,h("select",{name},Object.entries(choices).map(([value,text])=>h("option",{key:value,value},text))));
const modes={answer_sheet:"Answer sheet",notebook:"Notebook page"};
const images="image/png,image/jpeg,image/webp";
function Form({action,submit,children,locked=false}){
  const [busy,setBusy]=state(false),[error,setError]=state("");
  async function send(e){
    e.preventDefault();
    const data=new FormData(e.currentTarget);
    setBusy(true);setError("");
    try{await action(data,Object.fromEntries(data))}
    catch(err){setError(err.message)}finally{setBusy(false)}
  }
  return h("form",{onSubmit:send},h("fieldset",{disabled:busy||locked},children,
    error&&h("p",{role:"alert"},error),h("button",{type:"submit"},busy?"Working…":submit)));
}
const form=(submit,action,...kids)=>h(Form,{submit,action},...kids);
const heading=text=>h("h1",null,text);
const disclosure=(label,content)=>h("details",{className:"action"},h("summary",null,label),content);
const icon=kind=>h("svg",{width:26,height:26,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor",strokeWidth:1.5,"aria-hidden":true},
  h("path",{d:{
    teacher:"M4 20L8 19 21 6 17 2 4 15Z M14 5L18 9 M11 21H22",
    student:"M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20",
    scan:"M3 9V4H8M16 4H21V9M21 15V20H16M8 20H3V15M2 12H22M8 8H16M8 16H16"
  }[kind]}));
function Access({enter}){
  const [,role,page]=location.pathname.split("/");
  if(!["teacher","student"].includes(role))return h(React.Fragment,null,
    heading("Choose your portal"),
    el("div","grid",...["teacher","student"].map(r=>box(icon(r),title(r==="teacher"?"Teacher":"Student"),
      h("p",null,r==="teacher"?"Create courses and review student work.":"Study course materials and submit your work."),
      row(link("/"+r+"/login","Sign in","primary"),link("/"+r+"/signup","Create account"))))));
  const signup=page==="signup",label=role==="teacher"?"Teacher":"Student";
  const [show,reveal]=state(false);
  const [email,setEmail]=state(""),[password,setPassword]=state("");
  return el("div","access "+role,
    box(row(icon(role),link((role==="teacher"?"/student/":"/teacher/")+(signup?"signup":"login"),role==="teacher"?"Switch to student":"Switch to teacher")),heading(label+(signup?" signup":" login")),
      h("p",null,role==="teacher"?"Manage courses and review student work.":"Find your assignments, notes and feedback."),
      form(signup?"Create account":"Sign in",async(_,data)=>enter(await api(signup?"/signup":"/login",{...data,role})),
        signup&&field("Full name","name","text",{maxLength:80}),
        field("Email","email","email",{autoComplete:"username",maxLength:180,value:email,onChange:e=>setEmail(e.target.value)}),
        el("div","password",field(signup?"Password (10 characters minimum)":"Password","password",show?"text":"password",{minLength:signup?10:1,maxLength:128,autoComplete:signup?"new-password":"current-password",value:password,onChange:e=>setPassword(e.target.value)}),h("button",{type:"button",className:"reveal","aria-label":show?"Hide password":"Show password",onClick:()=>reveal(!show)},show?"Hide":"Show"))),
      link("/"+role+(signup?"/login":"/signup"),signup?"Already registered? Sign in":"Create a "+role+" account"),
      !signup&&btn("Fill demo credentials",()=>{setEmail(role+"@demo.local");setPassword("LocalDemo2026!")},"plain")));
}
function useOCR(){
  const [info,set]=state(null);
  effect(()=>{api("/ocr/status").then(set).catch(()=>set({error:true}))},[]);
  return info;
}
function QuickOCR(){
  const info=useOCR(),[result,set]=state(null);
  const available=info?.gemini||info?.tesseract||info?.windows;
  return h("details",{className:"scan"},
    h("summary",null,icon("scan"),"Scan to text",el("small","status",!info?"Checking…":info.error?"Status unknown":available?"Configured":"Unavailable")),
    !available?h("p",null,!info?"Checking OCR configuration…":info.error?"Could not check OCR status. Refresh to retry.":"No OCR provider is configured. You can still submit a scan through an assignment or transcribe it manually."):
    el("div","steps",
      h("p",null,info.gemini?"Scans are sent to Google Gemini for transcription.":info.tesseract?"Local Tesseract is configured for image files.":"Windows OCR · "+info.language+" · Best for printed text. Check handwriting manually."),
      h(Form,{submit:"Extract text",action:async data=>{set(null);set(await api("/ocr",data))}},
        h("div",{onChange:()=>set(null)},
          select("1. Choose document type","mode",modes),
          field("2. Select a scan · up to 8 MiB","file","file",{accept:images+(info.gemini?",application/pdf":"")}),
          h("p",null,"PNG, JPEG, WebP"+(info.gemini?" or PDF":"")))),
      result?.text?field("3. Review the transcription","result","textarea",{readOnly:true,value:result.text,rows:7}):
      h("p",{role:"status"},result?"No text detected. Try a clearer scan.":"3. Compare the extracted text with the original before using it.")));
}
function LibraryItem({course,teacher,count,open}){
  const [detail,set]=state();
  effect(()=>{api("/courses/"+course.id).then(set).catch(()=>set(null))},[course.id]);
  const work=teacher?" to review":" to submit";
  return h("article",null,
    row(el("div","grow",h("h2",null,course.title),
      el("small","status",count?count+work:teacher?"No pending reviews":"No outstanding assignments")),
      btn("Open course",()=>open(course.id),"primary")),
    detail&&el("div","preview",
      el("div","",h("strong",null,"Assignments ("+detail.assignments.length+")"),
        detail.assignments.length?btn((detail.assignments.find(a=>!a.submission)||detail.assignments[0]).question,()=>open({id:course.id,assignment:(detail.assignments.find(a=>!a.submission)||detail.assignments[0]).id}),"shortcut"):"No assignments yet"),
      el("div","",h("strong",null,"Study materials ("+detail.materials.length+")"),
        detail.materials.length?btn(detail.materials[0].title,()=>open({id:course.id,material:detail.materials[0].id}),"shortcut"):"No materials yet")));
}
function Dashboard({teacher,open}){
  const [data,set]=state(),[error,fail]=state("");
  effect(()=>{Promise.all([api("/courses"),api("/dashboard")]).then(set).catch(e=>fail(e.message))},[]);
  if(!data)return h("p",null,error||"Loading courses…");
  const [courses,pending]=data;
  const action=teacher?"Create course":"Join course";
  return h(React.Fragment,null,
    el("div","toolbar",heading("My courses"),
      disclosure(action,form(action,async(_,d)=>open((await api(teacher?"/courses":"/join",d)).id),
        teacher?field("Course title","title","text",{minLength:2,maxLength:100}):field("Join code","code","text",{minLength:6,maxLength:20})))),
    courses.length?[...courses].sort((a,b)=>(pending[b.id]||0)-(pending[a.id]||0)).map(c=>
      h(LibraryItem,{key:c.id,course:c,teacher,count:pending[c.id],open})):
      box(h("p",null,teacher?"Create a course to start posting assignments.":"Join a course using the code from your teacher.")),
    h(QuickOCR));
}
function Study({path}){
  const [result,set]=state();
  return box(form("Run",async(_,data)=>set(await api(path+"/study",data)),
    select("Task","task",{ask:"Find evidence for a question",summary:"Summarize",guide:"Make a study guide"}),
    field("Question","question","text",{required:false,maxLength:1200})),
    result&&el("div","result",title(result.mode),result.text,result.sources.map((s,i)=>h("details",{key:i,open:true},h("summary",null,"PDF page "+s.page),s.excerpt))));
}
function Suggestion({result,apply}){
  return el("section","suggestion",
    row(title("Suggested marks"),h("strong",null,result.score+"/100")),
    h("p",null,"MiniLM compares the text with each criterion. Equal weights, 0–2 points each. Check accuracy and any missed context."),
    result.criteria.map((item,index)=>h("div",{className:"criterion",key:index},
      row(el("strong","grow",item.criterion),h("strong",null,item.points+"/2")),
      item.evidence?h("blockquote",null,item.evidence):h("p",null,"No clear match."),
      item.tip&&h("p",null,item.tip))),
    btn("Use as editable draft",apply),
    h("small",null,"Only you can publish the final assessment."));
}
function NotebookUpload({info,text,revise,locked}){
  const [draft,setDraft]=state(""),[message,setMessage]=state(""),[version,reset]=state(0);
  const enabled=info?.windows||info?.gemini||info?.tesseract;
  function clear(){
    reset(n=>n+1);setDraft("");setMessage("");
  }
  function insert(append){
    const next=append?[text.trim(),draft.trim()].filter(Boolean).join("\n\n"):draft.trim();
    if(!draft.trim())return setMessage("Enter text or read the image again.");
    if(next.length>16000)return setMessage("Shorten the text to fit the 16,000 character transcript limit.");
    if(!append&&text.trim()&&!confirm("Replace the current transcript with this text?"))return;
    revise(next);clear();setMessage("Transcript updated. Save it to keep your edits.");
  }
  return el("section","notebook",
    h("h3",null,"Upload a notebook page"),
    h("p",null,"Choose an image from your device. The original submission stays unchanged."),
    h(Form,{key:version,locked,submit:"Read uploaded image",action:async data=>{
      setMessage("");setDraft("");
      if(!enabled)throw Error("OCR unavailable. Enter the text manually.");
      const body=new FormData();
      body.set("file",data.get("scan"));body.set("mode",data.get("mode"));
      const result=await api("/ocr",body);
      setDraft(result.text||"");
      setMessage(result.text?"Check the extracted text against your image before using it.":"No text detected. Try a clearer image.");
    }},
      h("div",{onChange:()=>{setDraft("");setMessage("")}},
        h(SheetInput,{notebook:true}),
        select("Image type","mode",{notebook:"Notebook page",answer_sheet:"Answer sheet"})),
      h("p",null,!info?"Checking OCR…":!enabled?"OCR unavailable. Enter a transcript manually.":info.gemini?"Reading sends this image to Google Gemini.":"Processed locally. Handwriting may need corrections."),
      btn("Clear image",clear)),
    h("p",{role:"status"},message),
    (draft||message.startsWith("Check the extracted"))&&h("fieldset",{disabled:locked},
      field("Extracted text","extracted","textarea",{value:draft,rows:5,onChange:e=>setDraft(e.target.value)}),
      row(text.trim()&&btn("Append to transcript",()=>insert(true),"primary"),
        btn(text.trim()?"Replace transcript":"Use transcript",()=>insert(false)))));
}
function Assessment({s,path,info,onPublish}){
  const [suggestion,suggest]=state(null),[score,setScore]=state(s.score??"");
  const [published,publish]=state(s.score!==null),[adopted,adopt]=state(false);
  function revise(value){
    edit(value);suggest(null);notify("");
    if(adopted){
      if(String(score)===String(suggestion?.score))setScore("");
      if(feedback===suggestion?.feedback)write("");
      adopt(false);notify("Answer changed. Recheck the rubric before publishing.");
    }
  }
  function apply(){
    if((score!==""||feedback)&&!confirm("Replace the working score and feedback with the suggestion?"))return;
    setScore(suggestion.score);write(suggestion.feedback);adopt(true);
    notify("Draft copied. Review the marks and feedback before publishing.");
  }
  const [text,edit]=state(s.transcript??s.answer),[feedback,write]=state(s.feedback||""),[note,notify]=state(""),[busy,wait]=state(false);
  async function assist(kind){
    wait(true);notify("Working…");
    try{
      const scan=kind==="ocr";
      const result=await api(path+"/"+kind,scan?{mode:mode}:{transcript:text});
      if(kind==="check"){
        adopt(false);suggest(result);notify("Private suggestion ready. Nothing published.");return;
      }
      if(!result.text)return notify("No text detected. Enter a transcription manually.");
      if(scan){
        if(text&&text!==s.answer&&!confirm("Replace the edited transcript?"))return notify("");
        revise([s.answer,result.text].filter(Boolean).join("\n\n"));
        notify(result.provider+" · Verify the transcript against the scan.");
      }else{
        if(feedback&&!confirm("Replace current feedback with the draft?"))return notify("");
        write(result.text);notify(result.mode+" · Review before publishing.");
      }
    }catch(e){notify(e.message)}finally{wait(false)}
  }
  const [mode,setMode]=state("answer_sheet");
  return box(title(s.name),el("p","status",published?"Published · edits require republication":"Awaiting teacher assessment"),s.has_scan&&h("img",{src:"/api"+path+"/scan",alt:"Submitted answer sheet"}),
    h(NotebookUpload,{info,text,revise,locked:busy}),
    h(Form,{submit:"Publish feedback",locked:busy,action:async(_,d)=>{
      if(!confirm("Publish "+d.score+"/100 and this feedback to "+s.name+"?"))return;
      await api(path+"/grade",{transcript:text,feedback,score:Number(d.score)});
      if(!published)onPublish();
      publish(true);adopt(false);suggest(null);notify("Feedback published to this student.");
    }},h("fieldset",{disabled:busy},
      s.has_scan&&info?.gemini&&h("p",null,"Reading the scan sends it to Google Gemini."),
      s.has_scan&&!(info?.gemini||info?.tesseract||info?.windows)&&h("p",null,info?"OCR unavailable. Enter the transcript manually.":"Checking OCR…"),
      s.has_scan&&(info?.gemini||info?.tesseract||info?.windows)&&row(h("select",{"aria-label":"Scan type",value:mode,onChange:e=>setMode(e.target.value)},Object.entries(modes).map(([v,l])=>h("option",{key:v,value:v},l))),btn("Read original scan with OCR",()=>assist("ocr"))),
      field("Answer or corrected transcript","transcript","textarea",{value:text,required:false,maxLength:16000,onChange:e=>revise(e.target.value)}),
      row(!published&&btn("Save private transcript",async()=>{
        wait(true);
        try{await api(path+"/transcript",{transcript:text});notify("Transcript saved. No grade or feedback has been published.")}
        catch(e){notify(e.message)}finally{wait(false)}
      }),btn("Check against rubric",()=>assist("check"),"primary"),btn("Draft feedback only",()=>assist("draft"))),
      h("p",null,"Check the text against the original first. Suggestions stay private."),
      suggestion&&h(Suggestion,{result:suggestion,apply}),
      h("p",{role:"status"},note),
      field("Score out of 100","score","number",{min:0,max:100,value:score,onChange:e=>{setScore(e.target.value)}}),
      field("Feedback","feedback","textarea",{value:feedback,maxLength:8000,onChange:e=>{write(e.target.value)}}))));
}
function Review({path,onPublish}){
  const info=useOCR();
  const [rows,set]=state(),[error,fail]=state("");
  effect(()=>{api(path).then(set).catch(e=>fail(e.message))},[path]);
  return rows?.length?rows.map(s=>h(Assessment,{key:s.id,info,onPublish,path:path+"/"+s.id,s})):h("p",null,error||(rows?"No submissions yet.":"Loading submissions…"));
}
function SheetInput({notebook=false}){
  const [src,preview]=state(""),[error,fail]=state("");
  const [file,setFile]=state(null);
  effect(()=>{
    if(!file)return;
    const reader=new FileReader();
    reader.onload=()=>preview(reader.result);
    reader.onerror=()=>fail("Cannot read the image. Choose another file.");
    reader.readAsDataURL(file);
    return ()=>reader.abort();
  },[file]);
  return h(React.Fragment,null,
    field((notebook?"Choose image":"Answer sheet")+" · PNG, JPEG or WebP up to 8 MiB","scan","file",{accept:images,required:notebook,onChange:e=>{
      const f=e.target.files[0];
      const invalid=f&&(f.size>8388608||!f.size||!images.split(",").includes(f.type));
      const msg=invalid?"Choose a non-empty PNG, JPEG or WebP up to 8 MiB.":"";
      e.target.setCustomValidity(msg);fail(msg);preview("");setFile(invalid?null:f);
    }}),error&&h("p",{role:"alert"},error),
    src&&h("figure",null,h("img",{src,alt:notebook?"Notebook image preview":"Answer sheet preview",onError:e=>{
      const msg="This image could not be displayed. Choose a readable scan.";
      e.currentTarget.closest("form").elements.scan.setCustomValidity(msg);fail(msg);
    }}),h("figcaption",null,notebook?"Preview of your selected image.":"Check that the whole answer is clear before sending.")));
}
function Course({id,teacher,back,target}){
  const root="/courses/"+id;
  const [revision,update]=state(0);
  const [course,set]=state(),[task,choose]=state(),[message,notify]=state("");
  async function load(note){
    try{const data=await api(root);
      set(data);update(i=>i+1);notify(note);window.scrollTo(0,0);
      const assignment=data.assignments.find(a=>a.id===target?.assignment);
      const material=data.materials.find(m=>m.id===target?.material);
      choose(note?null:material?{...material,study:true}:assignment)}catch(e){notify(e.message)}
  }
  effect(()=>{load("")},[id]);
  effect(()=>{if(task){const w=document.getElementById("work");w.focus();w.scrollIntoView()}},[task]);
  if(!course)return row(btn("All courses",back),message||"Loading course…");
  const materials=root+"/materials",assignments=root+"/assignments";
  return h(React.Fragment,null,btn("← All courses",back),
    heading(course.title),teacher&&h("p",null,"Student join code ",h("code",null,course.code)),
    h("p",{role:"status"},message),
    h("div",{className:"course",key:revision},
      box(title("Study materials"),teacher&&disclosure("Add PDF",form("Upload PDF",async d=>{await api(materials,d);await load("PDF uploaded.")},
        field("Material title","title","text",{minLength:2,maxLength:100}),field("Searchable PDF","file","file",{accept:"application/pdf"}))),
        course.materials.length?course.materials.map(m=>h("div",{className:"entry",key:m.id},h("h3",null,m.title),
          row(btn("Study PDF",()=>choose({study:true,...m})),link("/api"+materials+"/"+m.id+"/pdf","Download PDF")))):h("p",null,"No materials yet.")),
      box(title("Assignments"),teacher&&disclosure("New assignment",form("Post assignment",async(_,d)=>{await api(assignments,d);await load("Assignment posted.")},
        field("Question","question","textarea",{minLength:5,maxLength:2000}),field("Rubric · one equally weighted criterion per line","rubric","textarea",{minLength:3,maxLength:2000}))),
        course.assignments.length?course.assignments.map(a=>h("div",{className:"entry",key:a.id},h("h3",null,a.question),
          teacher||!a.submission?btn(teacher?(a.pending?"Review submissions ("+a.pending+")":"Review submissions"):"Submit answer sheet",()=>choose(a)):a.score===null?"Awaiting feedback":el("div","result",h("strong",null,a.score+"/100"),h("p",null,a.feedback)))):h("p",null,"No assignments yet."))),
    task&&h("section",{id:"work",tabIndex:-1,key:(task.study?"m":"a")+task.id},
      title(task.title||task.question),task.study?h(Study,{path:materials+"/"+task.id}):h(React.Fragment,null,
        el("p","result","Rubric\n"+task.rubric),teacher?h(Review,{onPublish:()=>set(old=>({...old,assignments:old.assignments.map(a=>
          a.id===task.id?{...a,pending:Math.max(0,a.pending-1)}:a)})),path:assignments+"/"+task.id+"/submissions"}):
        task.submission?box(task.score===null?"Submitted · awaiting feedback":el("div","result",title(task.score+"/100"),task.feedback)):box(form("Send to teacher",async d=>{
          if(!d.get("scan").size)d.delete("scan");
          await api(assignments+"/"+task.id+"/submit",d);await load("Answer submitted.");
        },field("Typed answer","answer","textarea",{required:false,maxLength:16000}),
          h(SheetInput),
          h("p",null,"One submission per assignment. Your teacher may use OCR and AI to review your work and decides the final grade."))))));
}
function App(){
  const [user,enter]=state(),[id,open]=state(),[error,fail]=state("");
  effect(()=>{api("/me").then(enter).catch(e=>e.status===401?enter(null):fail(e.message))},[]);
  effect(()=>{
    if(user)history.replaceState(null,"","/"+user.role+"/dashboard");
    else if(user===null&&location.pathname.endsWith("/dashboard"))history.replaceState(null,"",location.pathname.replace("dashboard","login"));
    document.title="LMS · "+(user?user.role+" dashboard":location.pathname.split("/").slice(1).join(" ")||"Learning workspace");
    window.scrollTo(0,0);
  },[user,id]);
  const teacher=user?.role==="teacher";
  return h(React.Fragment,null,h("header",null,
    el("div","brand",el("b","mark",""),"LMS",h("small",null,user?(teacher?"Teacher dashboard":"Student dashboard"):"Learning workspace")),
    user&&row(h("span",null,user.name),btn("Sign out",async()=>{try{await api("/logout",{});history.replaceState(null,"","/");open(null);fail("");enter(null)}catch(e){fail(e.message)}}))),
    h("main",null,error&&h("p",{role:"alert"},error),user===undefined?null:!user?h(Access,{enter}):id?h(Course,{id:id.id??id,target:id,teacher,back:()=>open(null)}):h(Dashboard,{teacher,open})));
}
ReactDOM.createRoot(document.getElementById("root")).render(h(App));

}
