from app.parser import extraer, parse_gs1


def test_sn_y_modelo_basicos():
    r = extraer("HP Inc.\nModel: LaserJet M404dn\nS/N: VNB3K12345\nMade in China")
    assert r.sn == "VNB3K12345"
    assert r.modelo == "LaserJet M404dn"


def test_etiquetas_en_espanol():
    r = extraer("Nº de serie: 2023-AB-0099\nModelo: Taladro TX-200\n")
    assert r.sn == "2023-AB-0099"
    assert r.modelo == "Taladro TX-200"


def test_misma_linea_y_valor_en_linea_siguiente():
    r = extraer("MODEL: X100   S/N: 99887766\n")
    assert r.modelo == "X100"
    assert r.sn == "99887766"
    r = extraer("SERIAL NUMBER\nABC123456\nP/N\n42-778-01")
    assert r.sn == "ABC123456"
    assert r.modelo == "42-778-01"


def test_serie_no_se_confunde_con_serial():
    r = extraer("SERIE 12345678")
    assert r.sn == "12345678"


def test_codigo_de_barras_corrige_ocr():
    # El OCR confunde 0 con O; el código de barras es el bueno
    r = extraer("S/N: CN0O12345\nMODEL: ABC", ["CN0012345"])
    assert r.sn == "CN0012345"


def test_codigo_de_barras_sin_texto():
    r = extraer("", ["SN5CG1234XYZ"])
    assert r.sn == "5CG1234XYZ"


def test_gs1():
    data = "0108412345678905" + "21SER0001\x1d" + "240MOD-77"
    assert parse_gs1(data) == {"01": "08412345678905", "21": "SER0001", "240": "MOD-77"}
    r = extraer("", [data])
    assert r.sn == "SER0001"
    assert r.modelo == "MOD-77"


def test_sin_datos():
    r = extraer("texto cualquiera\nsin etiquetas")
    assert r.sn == "" and r.modelo == ""
