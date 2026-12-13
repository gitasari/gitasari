# Child gauge zero-supply reward capture — PoC

Folder ini berisi proof-of-concept lokal untuk kandidat kerentanan Curve child gauge.

## Isi

- `poc_child_gauge_zero_supply.py` — PoC titanoboa.
- `sources/` — tiga file Vyper yang dipakai PoC: factory v2.0.1, child gauge v1.1.0, ERC20Mock.
- `requirements.txt` — dependensi untuk venv.
- `poc_output.txt` — output dari eksekusi terakhir.

## Cara jalankan

PoC dijalankan dengan environment yang sudah dipasang:

```bash
cd "/home/garapan/reports/Curve child gauge PoC"
/tmp/opencode/boa-env/bin/python poc_child_gauge_zero_supply.py
```

Untuk environment baru:

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python poc_child_gauge_zero_supply.py
```

## Hasil terverifikasi

Dari `poc_output.txt`:

```text
gauge ... version 1.1.0
last_update 1797169126 period_finish 1797773926 rate 16534391534391
supply 0
recover_remaining reverted: BoaError Revert(b'')
attacker LP staked 1 supply 1
attacker reward balance 10000000000000000000
gauge reward remaining 0
```

Artinya: distributor mengisi epoch `10 * 10**18` reward saat `totalSupply == 0`. Attacker masuk 1 wei LP tepat sebelum epoch selesai, lalu mengklaim seluruh `10 * 10**18`. `recover_remaining` juga gagal saat supply 0, sehingga distributor tidak bisa menyelamatkan sisa reward.

## Akar masalah

`_checkpoint_rewards` hanya memajukan `last_update` di dalam:

```vyper
if duration != 0 and _total_supply != 0:
```

Saat supply 0, `last_update` tetap di waktu deposit reward. Deposit pertama setelah supply 0 tidak melakukan checkpoint reward karena supply sebelum kredit masih 0. Claim berikutnya menghitung `duration` penuh dari `last_update` lama dan memberikannya ke satu-satunya staker.

## Status部署

Dokumentasi resmi Curve untuk [Child Gauge v1.2.0](https://docs.curve.finance/developer/gauges/xchain-gauges/child-gauge-v1-2-0) masih menunjukkan kondisi `if duration != 0 and _total_supply != 0:` yang sama.

Pemeriksaan read-only terhadap factory di Plasma, Unichain, Sonic, Ink, dan Etherlink menunjukkan implementation on-chain `0x9a09EC1205bF6c4B1C853e849cd7ec23dFea842e` dengan `version() == "1.2.0"`.

## Batas aman

PoC ini lokal. Tidak ada transaksi mainnet, tidak ada wallet, tidak ada dana yang dipindahkan. Jangan menjalankan ini terhadap mainnet dengan dana asli. Validator disarankan hanya melalui laporan privat ke `security@curve.finance`.

## Arsip tambahan

- `poc_amm_zero_balance.py` dan `poc_amm_output.txt` — uji kandidat AMM zero-balance; kandidat ditolak.
- `LAPORAN_KANDIDAT_AMM.md` — kesimpulan uji AMM.
- `RINGKASAN_KANDIDAT.md` — status semua kandidat dari empat area riset.
- `STATUS_KANDIDAT.md` — koreksi cakupan dan status terbaru.
- `research/` — catatan lengkap: `amm.md`, `stablecoin.md`, `core_dao.md`, `infra.md`.
- `sources/CurveStableSwapNG.vy` — source pool untuk PoC AMM.
