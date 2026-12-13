# Ringkasan seluruh kandidat Curve

Snapshot: 13 Desember 2026.

Semua catatan mentor/attacker sweep ada di folder `research/`:

- `research/amm.md`
- `research/stablecoin.md`
- `research/core_dao.md`
- `research/infra.md`

## Status cepat

| ID | Kandidat | Status | Bisa dilaporkan? |
|---|---|---|---|
| GAUGE-1 | ChildGauge zero-supply reward capture | Tervalidasi PoC + v1.2.0 live | Ya, lewat disclosure privat |
| AMM-1 | Zero-balance math freeze | Ditolak PoC | Tidak |
| STABLE-1 | crvUSD dust band health revert | Dikenal, test `xfail` | Tidak |
| CORE-1 | Sama dengan GAUGE-1 | Tervalidasi | Ya, jangan duplikat |
| CORE-2 | ChildGaugeFactory `mint_many` zero-pad revert | Source-confirmed, liveness rendah | Bisa sebagai info tambahan |
| CORE-3 | FeeDistributor claim div-by-zero setelah >20 minggu | Source-confirmed, ada workaround | Tidak prioritas |
| CORE-4 | LiquidityGaugeV2 zero-supply variant | Lower confidence, belum PoC | Tidak |
| CORE-5 | not_rollup relayer messenger trust | Deployment-dependent | Tidak tanpa data on-chain |
| INFRA-1 | Gnosis relayer menerima AMB message dari origin mana pun | Source-confirmed critical, belum on-chain/PoC | Perlu validasi dulu |
| INFRA-2 | `block.timestamp << 2 + 3` precedence bug | Source-confirmed medium | Perlu PoC/on-chain |
| INFRA-3 | `mint_many` `pass` bukan `continue` | Source-confirmed low | Bisa sebagai info |
| INFRA-4 | XYZ relayer origin check | needs-validation | Tidak |
| INFRA-5 | DutchAuctionBurner accounting/pricing | needs-PoC | Tidak |
| INFRA-6 | ChildGauge reward class | Known class | Tidak duplikat |

## Yang siap dilaporkan

Hanya **GAUGE-1** yang memenuhi syarat saat ini:

- PoC lokal berhasil: 1 wei LP mengklaim `10 * 10**18` reward penuh.
- `recover_remaining` revert saat supply 0.
- Implementation on-chain versi `1.2.0` di Plasma, Unichain, Sonic, Ink, Etherlink.
- Dokumentasi resmi v1.2.0 masih memuat kondisi `if duration != 0 and _total_supply != 0:`.

File laporan: `LAPORAN_DISCLOSURE.md`.

## Yang tidak boleh dilaporkan sekarang

- AMM-1: sudah diuji dan ditolak; lihat `LAPORAN_KANDIDAT_AMM.md`.
- STABLE-1: repo sendiri menandai `xfail(strict=True)`; sudah dikenal.
- INFRA-1 dan INFRA-2: kuat di source, tetapi belum tervalidasi terhadap bytecode/config deployed. Jangan klaim exploit mainnet tanpa itu.

## Urutan kerja jika ingin lanjut

1. Kirim GAUGE-1 ke `security@curve.finance`.
2. Validasi INFRA-1 dengan alamat deployed Gnosis relayer, AMB, dan Vault.
3. Buat PoC lokal untuk INFRA-2 (precedence `<<` vs `+`).
4. Jangan publikasikan PoC sampai Curve memberi waktu wajar.
