# Kandidat AMM zero-balance math freeze — hasil PoC

Tanggal: 13 Desember 2026.

## Kandidat

`stableswap-ng/contracts/main/CurveStableSwapNG.vy`:

- `:1090-1092` pada `get_D`: `for x in _xp: S += x`, lalu `D_P = D_P * D / x`
- `:1058` pada `get_y`: `c = c * D / (_x * N_COINS)`

Jika sebuah `x == 0`, pembagian Vyper safe math akan revert. Kandidat awal menyatakan pool bisa dibekukan setelah satu coin mencapai 0.

## PoC

File: `poc_amm_zero_balance.py`

Output: `poc_amm_output.txt`

Environment: titanoboa + vyper 0.3.10, factory mock, dua ERC20Mock 18 desimal, pool dua coin.

## Hasil

### A — `remove_liquidity_imbalance` untuk menguras coin0

```text
A imbalanced drain reverted
A after coin0 1000000000000000000000000 LP 2000000000000000000000000
```

Gagal. `_transfer_out` terjadi lebih dulu, tetapi `get_D_mem` dengan `new_balances[0] == 0` ikut revert dalam transaksi yang sama. State tidak berubah.

### B — `remove_liquidity_one_coin` seluruh LP

```text
B full one-coin reverted
B after coin0 1000000000000000000000000 LP 2000000000000000000000000
```

Gagal. Tidak ada state yang berubah.

### C — `remove_liquidity_one_coin` LP - 1 wei

```text
C one-coin lp-1 reverted
C after coin0 1000000000000000000000000 LP 2000000000000000000000000
C exchange SUCCEEDED
```

Gagal. Pool tetap bisa exchange.

### D — `remove_liquidity_one_coin` 1 wei LP terakhir

```text
D last wei one-coin reverted
D after coin0 1001000000000000000000000 LP 2000000000000000000000000
D exchange SUCCEEDED
```

Gagal. Pool tetap bisa exchange.

### E — `remove_liquidity` penuh

```text
E full balanced SUCCEEDED
E after coin0 0 coin1 0 LP 0
E exchange reverted
E withdraw_admin_fees SUCCEEDED
E recovery add after claim SUCCEEDED
```

Semua coin menjadi 0 dan LP 0. `exchange` revert karena memang tidak ada likuiditas. Setelah `withdraw_admin_fees` dan deposit baru, `add_liquidity` berhasil lagi.

## Kesimpulan

Kandidat **ditolak** untuk laporan bug.

Jalur yang saya uji tidak membuat pool terjebak dalam state satu coin bernilai 0 sementara coin lain tetap ada:

- imbalanced withdrawal yang akan membuat `x == 0` ikut revert di `get_D`;
- one-coin withdrawal penuh atau hampir penuh ikut revert;
- full balanced withdrawal memang membuat semua saldo 0, tetapi `add_liquidity` bisa memulihkan pool.

`exchange` revert setelah full withdrawal adalah perilaku normal untuk pool tanpa likuiditas, bukan freeze permanen.

## Batas pengujian

Hanya `CurveStableSwapNG.vy` dua coin yang diuji. Pola serupa di `CurveStableSwapNGMath.vy`, tricrypto-ng, dan twocrypto-ng tidak saya jalankan PoC-nya. Jangan mengklaim ketiganya rentan atau aman dari PoC ini.

Jika ingin memperluas,(next) langkah yang benar adalah PoC terpisah untuk tricrypto/twocrypto dengan precondition yang sama.
