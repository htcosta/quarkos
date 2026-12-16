# quarkos: FUTURE asks for RSA keys of at least 3072 bits, which a lot of the internet (certificate chains of Amazon, GlobalSign, GitLab and registry
# certificates of the lab) does not have yet. 2048 bit RSA is still considered safe; everything else of FUTURE stays: TLS 1.2 or newer,
# SHA-2 signatures only, no SHA-1 certificates, AES-256 and ChaCha20 ciphers only. Used as FUTURE:RSA2048 (docs/src/content/docs/admin/hardening/inventory.md H8). Idea from secureblue (Apache-2.0).
min_rsa_size = 2048
