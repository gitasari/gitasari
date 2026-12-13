# Private disclosure: ChildGauge zero-supply reward epoch capture

Tanggal snapshot: 13 Desember 2026.

Kontak: `security@curve.finance`

## Ringkasan

ChildGauge gagal memajukan `reward_data[token].last_update` saat `totalSupply == 0`. Jika distributor mengisi epoch reward ketika gauge kosong, atau supply turun ke nol di tengah epoch, seluruh interval kosong tetap dihitung dari `last_update` lama. Staker pertama yang masuk dengan 1 wei LP dapat mengklaim hampir seluruh epoch tersebut.

PoC lokal berhasil:

```text
supply 0
recover_remaining reverted
attacker LP staked 1
attacker reward balance 10000000000000000000
gauge reward remaining 0
```

Distributor mengisi `10 * 10**18` reward. Attacker menyetak 1 wei, mengklaim `10 * 10**18`, dan `reward_remaining` menjadi 0.

`recover_remaining` juga tidak bisa dipakai distributor saat supply 0, karena fungsi itu bergantung pada `last_update` yang tidak maju.

## Lingkup dan klasifikasi

Sesuai halaman bug bounty Curve:

> Issues which can lead to substantial loss of money, critical bugs like a broken liveness condition or irreversible loss of funds.

Temuan ini masuk karena:

- menyebabkan perpindahan dana distributor ke pihak yang tidak menyetak selama periode tersebut;
- dapat menguras satu epoch reward penuh per gauge yang terdampak;
- memblokir `recover_remaining` selama supply 0.

Dampak dibatasi oleh `reward_remaining` yang diisi distributor untuk epoch bersangkutan. Tidak ada bukti bahwa dana LP atau crvUSD mengalami kerugian langsung dari temuan ini.

Tidak saya tetapkan tier hadiah. Penilaian likelihood/severity ada di Curve.

## Komponen terdampak

- File: `contracts/gauge/child_gauge/implementation/implementation_v_110.vy`
- Versi lokal: `1.1.0`
- Pola yang sama juga ada di `implementation_v_100.vy`.
- Pola yang sama masih ada di dokumentasi resmi ChildGauge v1.2.0.
- Implementation on-chain terverifikasi di beberapa chain: `0x9a09EC1205bF6c4B1C853e849cd7ec23dFea842e`, `version() == "1.2.0"`.

Commit lokal:

```text
curve-core        4e4b53fbfba5209db4b5f13f71e3b8c7a3f8c5e4
curve-dao-contracts fa127b1cb7bf83e4f3d605f7244b7b4ed5ebe053
```

Sumber resmi v1.2.0:

- https://docs.curve.finance/developer/gauges/xchain-gauges/child-gauge-v1-2-0
- https://github.com/curvefi/curve-xchain-factory/blob/feat/reward-tokens/contracts/implementations/ChildGauge.vy

## Akar masalah

Di `_checkpoint_rewards`, kemajuan waktu dan akumulasi integral berada di dalam satu kondisi yang sama:

```vyper
integral: uint256 = self.reward_data[token].integral
period_finish: uint256 = self.reward_data[token].period_finish
last_update: uint256 = min(block.timestamp, period_finish)
duration: uint256 = last_update - self.reward_data[token].last_update

if duration != 0 and _total_supply != 0:
    self.reward_data[token].last_update = last_update

    rate: uint256 = self.reward_data[token].rate
    excess: uint256 = self.reward_remaining[token] - (period_finish - last_update + duration) * rate
    integral_change: uint256 = (duration * rate + excess) * 10**18 / _total_supply
    integral += integral_change
    self.reward_data[token].integral = integral
    self.reward_remaining[token] -= integral_change * _total_supply / 10**18
```

Ketika `_total_supply == 0`, `last_update` tidak berubah. Nilai `duration` berikutnya dihitung dari waktu deposit reward lama, bukan dari waktu saat supply kembali positif.

`deposit` memanggil checkpoint sebelum kredit supply:

```vyper
total_supply: uint256 = self.totalSupply
if is_rewards:
    self._checkpoint_rewards(_addr, total_supply, _claim_rewards, empty(address))

total_supply += _value
new_balance: uint256 = self.balanceOf[_addr] + _value
self.balanceOf[_addr] = new_balance
self.totalSupply = total_supply
```

Jadi deposit pertama setelah supply 0 tidak menyetak `reward_integral_for` ke integral baru. Setelah deposit, `claim_rewards` melihat `duration` penuh dan menghitung klaim untuk satu-satunya staker.

`recover_remaining` juga gagal:

```vyper
self._checkpoint_rewards(empty(address), self.totalSupply, False, empty(address))

period_finish: uint256 = self.reward_data[_reward_token].period_finish
assert period_finish < block.timestamp
assert self.reward_data[_reward_token].last_update >= period_finish
```

Pada supply 0, checkpoint tidak memajukan `last_update`, sehingga `assert last_update >= period_finish` gagal.

## Jalur eksploitasi

1. Cari child gauge dengan `totalSupply == 0` dan epoch reward aktif, atau tunggu supply turun ke 0 saat epoch berjalan.
2. Pastikan distributor tidak melakukan `deposit_reward_token` tambahan, karena itu mereset `last_update`.
3. Deposit 1 wei LP tepat sebelum `period_finish`.
4. Setelah `period_finish`, panggil `claim_rewards`.
5. Attacker menerima近 seluruh `duration * rate + excess` sebagai satu-satunya staker.
6. Withdraw LP jika ingin.

Tidak diperlukan peran admin, distributor, atau manager. Attacker hanya pengguna biasa.

## Bukti lokal

File PoC: `poc_child_gauge_zero_supply.py`

Cara jalankan:

```bash
cd "/home/garapan/reports/Curve child gauge PoC"
/tmp/opencode/boa-env/bin/python poc_child_gauge_zero_supply.py
```

Output tersimpan di `poc_output.txt`. Nilai timestamp dapat berubah tiap run, tetapi hubungan berikut tetap sama:

```text
reward amount:        10 * 10**18
supply sebelum deposit: 0
attacker stake:       1 wei LP
attacker reward:      10 * 10**18
reward_remaining:     0
recover_remaining:    revert
```

Warning `casted bytecode does not match compiled bytecode` dari boa muncul karena pemuatan minimal proxy; tidak mengubah hasil state dan bukan temuan.

## Status on-chain

Script: `check_live_versions.py`

Output: `live_version_check.txt`

Lima chain terverifikasi read-only memakai implementation yang sama dengan `version() == "1.2.0"`:

| Chain | RPC | Implementation on-chain | Version |
|---|---|---|---|
| Plasma | `https://rpc.plasma.to` | `0x9a09ec1205bf6c4b1c853e849cd7ec23dfea842e` | `1.2.0` |
| Unichain | `https://mainnet.unichain.org` | `0x9a09ec1205bf6c4b1c853e849cd7ec23dfea842e` | `1.2.0` |
| Sonic | `https://rpc.soniclabs.com` | `0x9a09ec1205bf6c4b1c853e849cd7ec23dfea842e` | `1.2.0` |
| Ink | `https://rpc-gel.inkonchain.com` | `0x9a09ec1205bf6c4b1c853e849cd7ec23dfea842e` | `1.2.0` |
| Etherlink | `https://node.mainnet.etherlink.com/` | `0x9a09ec1205bf6c4b1c853e849cd7ec23dfea842e` | `1.2.0` |

Manifest lokal masih mencatat `1.1.0`, tetapi factory on-chain sudah menunjuk ke implementation `1.2.0`.

Gagal diverifikasi karena RPC menolak: XDC (429), Arc (403), Stable (403), Robinhood (connection refused), TAC (403), Plume (403).

Saya belum memindai gauge live untuk menemukan gauge dengan `totalSupply == 0` dan epoch aktif secara bersamaan. Itu bukan syarat kode; itu hanya bukti eksploitasi di instance tertentu.

## Mengapa ini bukan issue yang sudah diketahui

Disclosure 2026-10-16 di `curvefi/security-incident-reports` membahas overflow `deposit_reward_token` akibat reward deposit tanpa batas. Itu berbeda:

- issue lama: deposit reward terlalu besar membuat `_checkpoint_rewards` revert;
- temuan ini: `last_update` tidak maju saat supply 0, sehingga reward interval kosong jadi klaim staker pertama;
- perbaikan lama: batas `2 ** (64 + 32)`, selective `claim_rewards`, `set_reward_invalidated`;
- perbaikan lama tidak mengubah kondisi `if duration != 0 and _total_supply != 0:`.

Dokumentasi resmi v1.2.0 juga tidak mencantumkan perbaikan untuk kondisi tersebut di daftar “What’s new in v1.2.0”.

## Perbaikan yang disarankan

Perbaikan minimum bukan sekadar memajukan `last_update`. Jika hanya `last_update` yang dimajukan, suku `excess` pada baris 287 akan mengkredit ulang selisih periode kosong.

Opsional yang benar:

1. Saat `_total_supply == 0` dan `duration != 0`, majukan `last_update` dan kurangi `reward_remaining` sebesar `duration * rate`, sehingga interval kosong dibakar atau disisihkan untuk distributor.
2. Atau, pada transisi `0 -> positive` di `deposit`, lakukan snapshot `reward_integral_for[_addr]` ke integral saat ini sebelum kredit supply.
3. Pastikan `recover_remaining` dapat menyelesaikan checkpoint saat supply 0, misalnya dengan jalur checkpoint khusus distributor/integral yang tidak bergantung pada `totalSupply`.

## Kebijakan pengungkapan

Saya tidak akan mempublikasikan PoC atau detail ini sebelum Curve memberikan waktu wajar untuk perbaikan, sesuai disclosure policy.

Laporan ini tidak berisi private key, claim code, credential, atau data pribadi. Tidak ada transaksi mainnet yang saya lakukan. Tidak ada wallet yang dipakai.

## Lampiran di folder

- `poc_child_gauge_zero_supply.py`
- `poc_output.txt`
- `check_live_versions.py`
- `live_version_check.txt`
- `sources/implementation_v_110.vy`
- `sources/factory_v_201.vy`
- `sources/ERC20Mock.vy`
- `requirements.txt`
- `README.md`
