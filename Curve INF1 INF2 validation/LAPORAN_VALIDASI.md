# Validasi INF-1 dan INF-2 terhadap bytecode, config, dan vault holdings

Tanggal: 13 Desember 2026.

Semua pemeriksaan bersifat read-only. Tidak ada transaksi, tidak ada wallet, tidak ada perubahan state.

## Ringkasan

| ID | Status setelah validasi | Kesimpulan |
|---|---|---|
| INF-1 | Source + config + bytecode terverifikasi; holdings sebagian | Kerentanan desain ada di deployed Gnosis relayer. Dampak finansial belum bisa dikuantifikasi karena holdings token vault tidak terverifikasi. |
| INF-2 | Deployed bytecode terverifikasi di 5 chain | Bug precedence ada di factory yang live. kondisi `timestamp << 5` benar-benar terdeploy. |

## INF-1 — Gnosis relayer tidak memeriksa origin AMB

### Target

- Relayer/Broadcaster: `0x22089A449ABdAd415d3B8476A501BFe70870C1a7`
- Gnosis Vault: `0x0B8c6A25904a1b8A0712Bc857390130a438c52AA`
- RPC: `https://rpc.gnosischain.com`
- Sumber: `curve-xgov/contracts/gnosis/GnosisRelayer.vy`

### Config on-chain

Dari `inf1_output.txt`:

```text
MESSENGER       0x75df5af045d91108662d8080fd1fefad6aa0bb59
OWNERSHIP_AGENT 0x383544581a70d2c4e4688d2c5c18c3941e0c8637
PARAMETER_AGENT 0x91304259119506185fd74e3950bdd65a7e03e15e
EMERGENCY_AGENT 0xefda01fe1de71c9bdcfd78a58ea34d9f8f8bde90
Vault owner     0x383544581a70d2c4e4688d2c5c18c3941e0c8637
```

Fakta penting:

- `MESSENGER` sama persis dengan Home AMB yang tercantum di `scripts/gnosis.py`.
- `OWNERSHIP_AGENT` sama persis dengan `owner()` Vault. Jadi jalur relayer → agent → Vault secara config benar.
- Tiga agent berbeda, seperti yang diharapkan constructor.

### Bytecode

Dari `inf1_output.txt`:

```text
relayer code bytes 707
selector relay(uint256,(address,bytes)[]) 0xf6caf910 present True
selector MESSENGER() 0x927ede2d present True
selector OWNERSHIP_AGENT() 0xb8eee20e present True
selector messageSender() 0xd67bdd25 present False
```

Artinya bytecode deployed mengandung entry point `relay` dan getter immutable, tetapi tidak mengandung selector `messageSender()`. Ini konsisten dengan source:

```vyper
assert msg.sender == MESSENGER
IAgent(self.agent[_agent]).execute(_messages)
```

Tidak ada pemeriksaan `IMessenger(MESSENGER).messageSender() == BROADCASTER`.

Catatan: compiled runtime lokal berukuran 579 byte, sedangkan deployed 707 byte. Perbedaan wajar karena immutable values disuntikkan saat deploy. Kesimpulan bytecode di sini memakai keberadaan selector, bukan byte-for-byte equality.

### Vault holdings

```text
Vault native balance 0
recent ERC20 Transfer logs to vault 0
```

Blok saat pemeriksaan: `49768718`. Rentang log: 100.000 blok terakhir.

Holdings token tidak dapat diverifikasi lewat API Blockscout karena endpoint mengembalikan HTTP 403. Tidak ada ERC20 Transfer ke vault dalam 100.000 blok terakhir, tetapi itu tidak membuktikan vault kosong.

Jadi:

- config exploit path terverifikasi;
- source dan bytecode terverifikasi;
- nilai yang bisa dicuri belum terukur.

### Kesimpulan INF-1

INF-1 naik dari `confirmed-source` menjadi **deployed-config verified**. Ini bukan lagi sekadar tebakan source. Namun jangan diklaim sebagai "drain berhasil" tanpa daftar token holdings atau PoC fork mainnet.

 Yang masih perlu:

1. verifikasi bytecode equality penuh dengan constructor args yang benar;
2. daftar token holdings Vault;
3. PoC read-only/fork terhadap AMB message path, bukan transaksi mainnet.

## INF-2 — Precedence `<<` vs `+` di ChildGaugeFactory

### Sumber

`curve-xchain-factory/contracts/ChildGaugeFactory.vy:132`:

```vyper
self.gauge_data[_gauge] = block.timestamp << 2 + 3
```

Dokumentasi layout `gauge_data`: `[last_request][has_counterpart][is_valid_gauge]`.

Fakta compiler: Vyper 0.3.10 mem-parsing `<<` lebih longgar dari `+`, sehingga ekspresi menjadi `block.timestamp << (2 + 3)`, bukan `(block.timestamp << 2) + 3`.

Bukti opcode dari kompilasi:

```text
TIMESTAMP PUSH1 0x5 SHL
```

Sequence byte: `4260051b`.

Versi benar akan menghasilkan:

```text
TIMESTAMP PUSH1 0x2 SHL PUSH1 0x3 ADD
```

Sequence byte: `4260021b600301`.

### Deployed bytecode

Dari `inf2_output.txt`:

| Chain | Factory | `version()` | bytecode `4260051b` | bytecode fixed | bytes |
|---|---|---|---|---|---|
| Plasma | `0x41D2c5128A7241EC1f7CE346B162C347C19548B7` | `2.0.1` | True | False | 4620 |
| Unichain | `0x8b3EFBEfa6eD222077455d6f0DCdA3bF4f3F57A6` | `2.0.1` | True | False | 4620 |
| Sonic | `0xf3A431008396df8A8b2DF492C913706BDB0874ef` | `2.0.1` | True | False | 4711 |
| Ink | `0xe61Fb97Ef6eBFBa12B36Ffd7be785c1F5A2DE66b` | `2.0.1` | True | False | 4711 |
| Etherlink | `0x41D2c5128A7241EC1f7CE346B162C347C19548B7` | `2.0.1` | True | False | 4620 |

### Kesimpulan INF-2

INF-2 terverifikasi sebagai **deployed bug**, bukan hanya bug source. Lima chain yang dicek memakai factory versi `2.0.1` dengan opcode buggy. Tidak ada dari mereka yang memakai urutan fixed.

Dampak tetap sesuai catatan awal:

- bit `mirrored` terhapus setelah request pertama;
- `last_request()` menjadi 8x waktu nyata;
- automatic emission request berhenti setelah request pertama;
- manual `transmit_emissions` masih bisa dipakai, jadi ini broken liveness/corrupted accounting, bukan direct fund loss.

## File bukti

- `validate_inf1.py`
- `inf1_output.txt`
- `validate_inf2.py`
- `inf2_output.txt`
- `keccak256.py`

## Batas

- Tidak ada eksekusi transaksi atau fork mainnet.
- INF-1 belum punya bukti holdings token Vault.
- INF-2 belum diuji dengan state-changing PoC; pembuktian memakai source + bytecode sequence.
- Hanya lima chain yang diperiksa untuk INF-2.
- RPC publik bisa berubah perilaku; simpan output ini sebagai snapshot.
