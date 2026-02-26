from mf2s2.supersonic.encrypt_login_password import encrypt_login_password


def test_encrypt_login_password_matches_frontend() -> None:
    assert encrypt_login_password("123456") == "e6+jQ26AESREiBBuKM1u1A=="
