# Status cakupan kandidat — update terakhir

Snapshot: 13 Desember 2026.

Folder ini sekarang berisi dua hasil uji:

1. **Gauge zero-supply reward capture** — tervalidasi, siap dilaporkan.
2. **AMM zero-balance math freeze** — diuji dengan `poc_amm_zero_balance.py`, ditolak.

File utama:

- `LAPORAN_DISCLOSURE.md` — laporan gauge.
- `LAPORAN_KANDIDAT_AMM.md` — hasil uji AMM.
- `RINGKASAN_KANDIDAT.md` — ringkasan semua kandidat dari empat area riset.
- `research/` — catatan lengkap: AMM, stablecoin, core/DAO, infra.

Koreksi atas catatan sebelumnya: klaim bahwa kedua kandidat sudah divalidasi PoC tidak benar. Saat ini keduanya sudah diuji, tetapi hanya kandidat gauge yang lolos.

AMM gagal karena jalur menuju `x == 0` ikut revert sebelum state berubah. Full balanced withdrawal membuat semua saldo 0, tetapi pool bisa dipulihkan dengan `add_liquidity`.

Tidak ada kandidat lain yang saya anggap siap dilaporkan tanpa validasi tambahan. Lihat `RINGKASAN_KANDIDAT.md`.
