import { act, render, screen, waitFor } from '@testing-library/react'
import '@testing-library/jest-dom/vitest'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { FavoritesProvider, useFavorites } from './favorites'
import * as songs from './songs'

vi.mock('./supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))
vi.mock('./songs')

function Probe() {
  const { ids, ready, toggle } = useFavorites()
  return (
    <div>
      <output data-testid="ids">{[...ids].sort().join(',')}</output>
      <output data-testid="ready">{String(ready)}</output>
      <button onClick={() => toggle('new', false)}>add-new</button>
      <button onClick={() => toggle('old', true)}>remove-old</button>
    </div>
  )
}

beforeEach(() => vi.clearAllMocks())

describe('FavoritesProvider', () => {
  it('初始載入合併載入前的本機切換，不覆蓋', async () => {
    let load: (v: string[]) => void = () => {}
    vi.mocked(songs.listFavoriteIds).mockReturnValue(new Promise((r) => (load = r)))
    vi.mocked(songs.toggleFavorite).mockResolvedValue()
    render(<FavoritesProvider><Probe /></FavoritesProvider>)
    await act(async () => screen.getByText('add-new').click())
    await act(async () => screen.getByText('remove-old').click())
    await act(async () => load(['old', 'other']))
    await waitFor(() => expect(screen.getByTestId('ready')).toHaveTextContent('true'))
    expect(screen.getByTestId('ids')).toHaveTextContent('new,other')
  })
})
