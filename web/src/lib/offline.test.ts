import { describe, expect, it, vi } from 'vitest'
import { sampleSheet } from '../test/sheetFixture'
import { buildOfflineHtml, offlineFileName } from './offline'

vi.mock('./supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

// 模擬 sheet_template.html 的佔位字（Python 舊路徑用的格式）
const TEMPLATE = `<!DOCTYPE html><html><head><title>__TITLE__</title></head><body>
<audio id="player" preload="auto" src="__AUDIO_SRC__"></audio>
<script>
let SONG = __SONG_DATA__;
if (SONG) init();
</script></body></html>`

// 模擬 web/public/sheet.html（佔位字已經被 sheet_builder --runtime 填掉）
const RUNTIME = `<!DOCTYPE html><html><head><title>跟譜</title></head><body>
<audio id="player" preload="auto" src=""></audio>
<script>
let SONG = null;
if (SONG) init();
</script></body></html>`

function dataOf(html: string): unknown {
  const js = /let SONG = (.*);\n/.exec(html)![1]
  // eslint-disable-next-line no-new-func
  return new Function(`return ${js}`)()
}

describe('buildOfflineHtml', () => {
  it('把樂譜資料直接放進網頁，標題是「歌名 - 歌手」', () => {
    for (const template of [TEMPLATE, RUNTIME]) {
      const html = buildOfflineHtml(template, sampleSheet())
      expect(html).toContain('<title>測試之歌 - 測試歌手</title>')
      expect(html).toContain('let SONG = {')
      expect(html).not.toContain('__SONG_DATA__')
      expect(html).not.toContain('__AUDIO_SRC__')
      expect(html).not.toContain('__TITLE__')
      expect(html).toContain('src=""')
      expect(dataOf(html)).toEqual(sampleSheet())
    }
  })

  it('不含音檔、臨時網址或 Supabase 的任何東西', () => {
    const song = {
      ...sampleSheet(),
      audio_path: 'S001.m4a',
      audioUrl: 'https://x.supabase.co/storage/v1/object/sign/audio/S001.m4a?token=abc',
    }
    const html = buildOfflineHtml(TEMPLATE, song)
    expect(html).not.toContain('.m4a')
    expect(html).not.toContain('token=')
    expect(html).not.toContain('supabase')
  })

  it('歌詞裡的 </script> 與 U+2028 不會跑出 <script>', () => {
    const song = sampleSheet()
    const lyric = song.rows[1]
    if (lyric.type !== 'lyric') throw new Error('fixture')
    lyric.cells[0].c = '</script><script>alert(1)</script>'
    lyric.cells[1].c = '\u2028$&$\''
    const html = buildOfflineHtml(TEMPLATE, song)
    const script = html.split('<script>')[1]
    expect(script.indexOf('</script>')).toBe(script.lastIndexOf('</script>'))
    expect(html).not.toContain('\u2028')
    expect(dataOf(html)).toEqual(song)
  })

  it('標題會做 HTML 跳脫', () => {
    const html = buildOfflineHtml(TEMPLATE, sampleSheet({ title: '<b>&', artist: '"x"' }))
    expect(html).toContain('<title>&lt;b&gt;&amp; - &quot;x&quot;</title>')
  })

  it('沒有歌手時標題只有歌名', () => {
    expect(buildOfflineHtml(TEMPLATE, sampleSheet({ artist: '' }))).toContain('<title>測試之歌</title>')
  })
})

describe('offlineFileName', () => {
  it('用「歌名 - 歌手.html」，去掉檔名不能用的字元', () => {
    expect(offlineFileName(sampleSheet())).toBe('測試之歌 - 測試歌手.html')
    expect(offlineFileName(sampleSheet({ title: 'a/b:c*?', artist: '' }))).toBe('a_b_c__.html')
    expect(offlineFileName(sampleSheet({ title: '  ..  ', artist: '' }))).toBe('跟譜.html')
  })
})
