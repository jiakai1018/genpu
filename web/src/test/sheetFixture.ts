import type { SheetData } from '../lib/sheetBridge'

/** 測試用的小份樂譜資料（格式同 sheet_data() 的輸出）。 */
export function sampleSheet(over: Partial<SheetData> = {}): SheetData {
  return {
    song_id: 'F001',
    title: '測試之歌',
    artist: '測試歌手',
    key: [0, 'major'],
    rows: [
      { type: 'inst', label: '前奏', start: 0.5, end: 4, chords: [{ t: 0.5, chord: [0, 'maj', 0] }] },
      {
        type: 'lyric', start: 4, end: 7.5, section: '主歌 1', kind: 'verse',
        cells: [
          { c: '天', t: 4, chord: [9, 'min', 9], ct: 4 },
          { c: '空', t: 4.6, chord: null },
        ],
      },
    ],
    sections: [{ label: '主歌 1', start: 4, kind: 'verse' }],
    youtube: { id: 'dQw4w9WgXcQ', offset: 1.5 },
    timeline: [
      { s: 0.5, e: 4, chord: [0, 'maj', 0] },
      { s: 4, e: 7.5, chord: [9, 'min', 9] },
    ],
    downbeats: [0.5, 2.5, 4.5],
    beats: [0.5, 1, 1.5],
    ...over,
  }
}
