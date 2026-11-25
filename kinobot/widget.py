"""HTML-виджет выбора варианта фильма (Bot API 10.4, aiogram >= 3.32).

Виджет — фиксированный HTML + состояние chat_data (JSON, <= 1024 байт),
которое пишет только бот. Тап по карточке шлёт запрос 'pick:<film_id>',
кнопка «Ещё» — 'more'. Результат выбора бот показывает правкой chat_data.
"""
import json

# Максимум, чтобы chat_data влезло в 1024 байта с запасом
MAX_NAME = 42
WINDOW = 5        # сколько вариантов в окне — как PICKER_WINDOW в bot.py

PICKER_HTML = """<style>
*{box-sizing:border-box}
body{margin:0;padding:10px 12px 12px}
#tr{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none;gap:8px}
#tr::-webkit-scrollbar{display:none}
.c{flex:0 0 80%;scroll-snap-align:center;border:1px solid var(--tg-theme-section-separator-color,#8884);border-radius:14px;padding:12px}
.c h3{margin:2px 0 4px;font-size:16px;line-height:1.25}
.c .m{color:var(--tg-theme-hint-color);font-size:13px}
.c .r{color:var(--tg-theme-button-color);font-weight:600}
.c button{width:100%;margin-top:10px}
#dots{display:flex;gap:5px;justify-content:center;margin:9px 0 2px}
#dots i{width:6px;height:6px;border-radius:3px;background:var(--tg-theme-hint-color)}
#dots i.on{background:var(--tg-theme-button-color)}
#more{width:100%;margin-top:8px}
#msg{min-height:18px;color:var(--tg-theme-hint-color);font-size:13px;text-align:center;margin-top:8px}
.done{border:1px solid var(--tg-theme-button-color);text-align:center;padding:18px 12px}
.done h3{color:var(--tg-theme-button-color)}
.err{color:var(--tg-theme-destructive-text-color,#e53935);text-align:center;margin-top:8px;font-size:13px}
</style>
<div id="app"></div>
<script>
const W=window.TelegramWidget,$=id=>document.getElementById(id);
const KIND={film:'\\uD83C\\uDFAC',serial:'\\uD83D\\uDCE1'};
let idx=0;
function st(){try{return JSON.parse(W.chatData)}catch(e){return null}}
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function draw(){
  const d=st(),a=$('app');idx=0;
  if(!d){a.innerHTML='<div class="m">Виджет устарел — отправь запрос ещё раз.</div>';return}
  if(d.d){a.innerHTML='<div class="c done"><h3>✅ Опубликовано в канале</h3><div class="m">'+esc(d.dn||'')+'</div></div>';return}
  const items=d.i||[];
  a.innerHTML='<div id="tr">'+items.map(it=>
    '<div class="c"><div class="m">'+(KIND[it[4]]||'\\uD83C\\uDF9E')+'</div>'
    +'<h3>'+esc(it[1])+'</h3>'
    +'<div class="m">'+(it[2]?it[2]+' · ':'')+(it[3]?'⭐ '+Number(it[3]).toFixed(1):'без рейтинга')+'</div>'
    +'<button data-id="'+it[0]+'">Выбрать</button></div>').join('')+'</div>'
    +(items.length>1?'<div id="dots">'+items.map(()=>'<i></i>').join('')+'</div>':'')
    +(d.m?'<button id="more">➡️ Ещё варианты</button>':'')
    +(d.e?'<div class="err">'+esc(d.e)+'</div>':'')
    +'<div id="msg"></div>';
  const tr=$('tr');
  if(tr&&items.length>1){
    const dots=$('dots').children;
    tr.addEventListener('scroll',()=>{
      const n=Math.max(0,Math.min(items.length-1,Math.round(tr.scrollLeft/(tr.scrollWidth/items.length))));
      if(n!==idx){idx=n;for(let i=0;i<dots.length;i++)dots[i].className=i===n?'on':''}
    },{passive:true});
    tr.children[0]&&tr.children[0].scrollIntoView({inline:'start',block:'nearest'});
  }
  items.forEach((it,n)=>{
    const b=tr.children[n].querySelector('button');
    b.onclick=()=>pick(it[0],b);
  });
  const m=$('more');if(m)m.onclick=more;
}
function msg(t){const m=$('msg');if(m)m.textContent=t}
function pick(id,b){
  if(!W)return;b.disabled=true;b.textContent='…';msg('Публикую в канал…');
  W.request('pick:'+id).then(r=>{
    msg(r&&r.result?r.result:'Готово ✅');
  },e=>{b.disabled=false;b.textContent='Выбрать';msg('Не отправилось: '+e.code);});
}
function more(){
  const b=$('more');if(b)b.disabled=true;msg('Загружаю…');
  W.request('more').then(()=>{msg('')},e=>{
    msg('Не загрузилось: '+e.code);if(b)b.disabled=false;
  });
}
if(W){W.onEvent('chatDataChanged',draw);draw();}
</script>"""


def widget_data(p: dict, err: str = None, done: str = None) -> str:
    """chat_data для виджета: окно из PICKER_WINDOW вариантов или финальное состояние.

    p — запись PENDING: hits, pos, api_more. done — название опубликованного фильма,
    err — текст ошибки, который виджет покажет под списком."""
    if done is not None:
        return json.dumps({"d": 1, "dn": done[:60]}, ensure_ascii=False)
    if p is None:
        # поиска уже нет в памяти — показываем только текст ошибки
        return json.dumps({"e": (err or "Варианты устарели — отправь запрос ещё раз")[:200]},
                          ensure_ascii=False)
    window = p["hits"][p["pos"]:p["pos"] + WINDOW]
    items = [
        [
            h.film_id,
            h.name[:MAX_NAME],
            h.year,
            round(h.rating, 1) if h.rating else None,
            h.kind,
        ]
        for h in window
    ]
    more = p["pos"] + WINDOW < len(p["hits"]) or p["api_more"]
    data = {"i": items, "m": 1 if more else 0}
    if err:
        data["e"] = err[:200]
    out = json.dumps(data, ensure_ascii=False)
    # chat_data <= 1024 байт: если не влезло — укорачиваем названия
    while len(out.encode("utf-8")) > 1000 and items:
        for it in items:
            it[1] = it[1][: max(10, len(it[1]) - 10)]
        out = json.dumps(data, ensure_ascii=False)
    return out
