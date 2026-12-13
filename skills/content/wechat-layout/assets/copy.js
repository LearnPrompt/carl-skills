const article=document.getElementById('article');
const status=document.getElementById('status');
const title=__TITLE_JSON__;
function legacyCopy(html,text){
  const handler=e=>{e.clipboardData.setData('text/plain',text);if(html!==null)e.clipboardData.setData('text/html',html);e.preventDefault()};
  document.addEventListener('copy',handler);
  try {if(!document.execCommand('copy'))throw Error('clipboard unavailable');}
  finally {document.removeEventListener('copy',handler);}
}
async function copyBody(html,text){
  try {
    if(!navigator.clipboard||!window.ClipboardItem)throw Error('fallback');
    await navigator.clipboard.write([new ClipboardItem({
      'text/html':new Blob([html],{type:'text/html'}),
      'text/plain':new Blob([text],{type:'text/plain'})
    })]);
  } catch(error){legacyCopy(html,text);}
}
document.getElementById('copy').onclick=async()=>{
  try {
    await copyBody(article.innerHTML,article.innerText);
    status.textContent='正文已复制，请在公众号粘贴并检查图片';
  } catch(error){status.textContent='请点选中正文，再按 ⌘C / Ctrl+C';}
};
const copyPlaceholders=document.getElementById('copyPlaceholders');
if(copyPlaceholders)copyPlaceholders.onclick=async()=>{
  const template=document.getElementById('articlePlaceholders');
  const textSource=document.createElement('div');
  textSource.style.cssText='position:absolute;left:-10000px;width:677px';
  textSource.append(template.content.cloneNode(true));
  document.body.append(textSource);
  const text=textSource.innerText;
  textSource.remove();
  try {
    await copyBody(template.innerHTML,text);
    status.textContent='图片占位版已复制，请按编号插入原图';
  } catch(error){status.textContent='复制未成功，请再点一次「复制正文（图片占位）」';}
};
document.getElementById('copyTitle').onclick=async()=>{
  try {try {await navigator.clipboard.writeText(title);}catch(e){legacyCopy(null,title);}status.textContent='标题已复制';}
  catch(e){status.textContent='请手动选择页面标题复制';}
};
document.getElementById('select').onclick=()=>{const s=window.getSelection(),r=document.createRange();r.selectNodeContents(article);s.removeAllRanges();s.addRange(r);status.textContent='已选中正文，按 ⌘C / Ctrl+C 复制'};
