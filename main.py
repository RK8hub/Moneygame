
import requests
from fastapi import FastAPI, HTTPException

# ==================================
# CONFIGURACION CAPITAL.COM
# ==================================

API_PASSWORD = "123456789Aa@"
API_KEY = "fv6MGE7rYcg9VZv2"
ACCOUNT_CAPITAL = "kayroabraham@gmail.com"

BASE_URL = "https://demo-api-capital.backend-capital.com"

app = FastAPI(title="Kayro Trading Bot")


# ==================================
# PAGINA PRINCIPAL
# ==================================

@app.get("/")
def inicio():
    return {
        "mensaje": "Kayro Trading Bot funcionando",
        "estado": "Activo"
    }


# ==================================
# CONECTAR Y CONSULTAR SALDO DEMO
# ==================================

@app.get("/capital/saldo")
def consultar_saldo():

    try:

        # 1. AUTENTICACION

        url_login = f"{BASE_URL}/api/v1/session"

        headers = {
            "X-CAP-API-KEY": API_KEY,
            "Content-Type": "application/json"
        }

        datos = {
            "identifier": ACCOUNT_CAPITAL,
            "password": API_PASSWORD,
            "encryptedPassword": False
        }

        respuesta = requests.post(
            url_login,
            headers=headers,
            json=datos,
            timeout=20
        )

        respuesta.raise_for_status()

        # 2. OBTENER TOKENS

        cst = respuesta.headers.get("CST")
        security = respuesta.headers.get("X-SECURITY-TOKEN")

        if not cst or not security:
            raise HTTPException(
                status_code=502,
                detail="Capital.com no devolvio los tokens"
            )

        print("Autenticacion exitosa con Capital.com")

        # 3. CONSULTAR CUENTAS

        url_cuentas = f"{BASE_URL}/api/v1/accounts"

        headers_cuenta = {
            "CST": cst,
            "X-SECURITY-TOKEN": security
        }

        cuentas = requests.get(
            url_cuentas,
            headers=headers_cuenta,
            timeout=20
        )

        cuentas.raise_for_status()

        resultado = cuentas.json()

        # 4. EXTRAER INFORMACION

        balances = []

        for cuenta in resultado.get("accounts", []):

            balance = cuenta.get("balance", {})

            balances.append({
                "cuenta": cuenta.get("accountName"),
                "moneda": cuenta.get("currency"),
                "saldo_total": balance.get("balance"),
                "dinero_disponible": balance.get("available"),
                "ganancias_perdidas": balance.get("profitLoss"),
                "depositos": balance.get("deposit")
            })

        if not balances:
            raise HTTPException(
                status_code=404,
                detail="No se encontraron cuentas"
            )

        # 5. DEVOLVER RESULTADO

        return {
            "estado": "success",
            "tipo": "DEMO",
            "cuentas": balances
        }

    except requests.RequestException as error:

        print("\n========== ERROR CAPITAL.COM ==========")
        print("ERROR:", repr(error))

        if error.response is not None:
            print("STATUS:", error.response.status_code)
            print("RESPUESTA:", error.response.text[:1000])

        print("=======================================\n")

        raise HTTPException(
            status_code=502,
            detail="Error de comunicacion con Capital.com. Revisa la terminal."
        )

    except HTTPException:
        raise

    except (ValueError, KeyError, TypeError) as error:

        print("ERROR PROCESANDO RESPUESTA:", repr(error))

        raise HTTPException(
            status_code=502,
            detail="No se pudo procesar la respuesta de Capital.com"
        )
