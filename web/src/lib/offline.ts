import { sheetOnly, type SheetData } from './sheetBridge'

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!)
}

/** 「歌名 - 歌手」，沒有歌手時只有歌名。 */
export function offlineTitle(song: SheetData): string {
  return song.artist ? `${song.title} - ${song.artist}` : song.title
}

/**
 * 把樂譜資料轉成可以放進 <script> 的 JavaScript 字面值：
 * 所有 `<` 都換成 Unicode 跳脫（歌詞裡的 </script>、<!-- 都跑不出去），U+2028/2029 也跳脫。
 */
function songLiteral(song: SheetData): string {
  return JSON.stringify(sheetOnly(song))
    .replace(/</g, '\\u003c')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029')
}

/**
 * 產生「離線版」單一 HTML：用譜面模板（通常是 fetch 來的 /sheet.html），把樂譜資料直接寫進去。
 * 不含音檔、臨時網址或任何 Supabase 資訊，打開後只能看譜（有 YouTube 時可以用 YouTube 播放）。
 */
export function buildOfflineHtml(template: string, song: SheetData): string {
  const data = songLiteral(song)
  const title = escapeHtml(offlineTitle(song))
  let html = template
  // 一律用函式當取代值，歌詞裡的 $& 之類的字不會被當成特殊符號
  if (html.includes('__SONG_DATA__')) html = html.replace('__SONG_DATA__', () => data)
  else if (/let SONG = null;/.test(html)) html = html.replace(/let SONG = null;/, () => `let SONG = ${data};`)
  else throw new Error('譜面模板格式不對，無法產生離線版')
  html = html.replace(/__AUDIO_SRC__/g, '')
  html = html.replace(/(<audio id="player"[^>]*\ssrc=")[^"]*(")/, (_m, a: string, b: string) => a + b)
  if (html.includes('__TITLE__')) html = html.replace(/__TITLE__/g, () => title)
  else html = html.replace(/<title>[^<]*<\/title>/, () => `<title>${title}</title>`)
  return html
}

/** 下載檔名：「歌名 - 歌手.html」，去掉檔名不能用的字元。 */
export function offlineFileName(song: SheetData): string {
  const name = offlineTitle(song)
    // eslint-disable-next-line no-control-regex
    .replace(/[\\/:*?"<>|\u0000-\u001f\u007f]/g, '_')
    .replace(/^[\s.]+|[\s.]+$/g, '')
    .slice(0, 100)
  return `${name || '跟譜'}.html`
}

/** 讓瀏覽器把 HTML 存成檔案。 */
export function downloadHtml(html: string, fileName: string): void {
  const url = URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = fileName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
