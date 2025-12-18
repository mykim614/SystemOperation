import gspread
import warnings
import pandas as pd
from datetime import timedelta
from oauth2client.service_account import ServiceAccountCredentials

# FutureWarning 무시 설정
pd.set_option('future.no_silent_downcasting', True)
warnings.filterwarnings('ignore', category=FutureWarning)

# =============================
# 설정
# =============================
SPREADSHEET_ID = '109VglVxUSND0stL1u4cODpR2qK1l13gY7FBkxBiwyfg'
SOURCE_SHEET = 'data'
DEST_SHEET = 'product_listup2'
CREDENTIAL_FILE = 'management-375509-dbfccea9391d.json'

# =============================
# Google Sheet 연결
# =============================
scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive"
]
creds = ServiceAccountCredentials.from_json_keyfile_name(CREDENTIAL_FILE, scope)
client = gspread.authorize(creds)

sheet = client.open_by_key(SPREADSHEET_ID)
source_ws = sheet.worksheet(SOURCE_SHEET)
dest_ws = sheet.worksheet(DEST_SHEET)

# =============================
# 데이터 로드
# =============================
df = pd.DataFrame(source_ws.get_all_records())

df['시작일'] = pd.to_datetime(df['시작일'])
df['종료일'] = pd.to_datetime(df['종료일'])

# 디버깅: 데이터 확인
print("전체 데이터 개수:", len(df))
print("시작일 범위:", df['시작일'].min(), "~", df['시작일'].max())
print("종료일 범위:", df['종료일'].min(), "~", df['종료일'].max())

results = []

# 전체 기간의 모든 날짜를 순회
all_dates = pd.date_range(df['시작일'].min(), df['종료일'].max())
for date in all_dates:
    today = df[(df['시작일'].dt.date <= date.date()) & (df['종료일'].dt.date >= date.date())].copy()
    print(f"{date.strftime('%Y-%m-%d')}: {len(today)}개 상품")
    
    if today.empty:
        continue

    # 신청 순서 점수
    today = today.sort_values('등록일')
    total = len(today)

    def order_score(idx):
        ratio = ((idx + 1) / total) * 100
        if ratio <= 20: return 5
        if ratio <= 40: return 4
        if ratio <= 60: return 3
        if ratio <= 80: return 2
        return 1

    today.loc[:, '신청순서점수'] = [order_score(i) for i in range(total)]

    # 단독/최저가 점수
    today.loc[:, '단독점수'] = today[['단독여부', '최저가여부']].any(axis=1).astype(int) * 3

    # 할인율 차이 점수
    diff = today['요청 할인율'] - today['현재 할인율']
    today.loc[:, '할인차점수'] = diff.apply(
        lambda x: 5 if x >= 60 else
                  4 if x >= 45 else
                  3 if x >= 30 else
                  2 if x >= 15 else 1
    )

    today.loc[:, '평가점수'] = (
        today['신청순서점수'] +
        today['단독점수'] +
        today['할인차점수']
    )

    today.loc[:, '노출일'] = date.strftime('%Y-%m-%d')

    today = today.sort_values(
        ['평가점수', '단독점수', '할인차점수', '등록일'],
        ascending=[False, False, False, True]
    )

    top50 = today.head(5).copy()
    top50.loc[:, '승인여부'] = 'True'
    results.append(top50)

# =============================
# 결과 저장
# =============================
final_df = pd.concat(results)
cols = final_df.columns.tolist()
if '노출일' in cols:
    cols.remove('노출일')
    cols.insert(0, '노출일')
    final_df = final_df[cols]

date_columns = ['시작일', '종료일', '등록일']
for col in date_columns:
    if col in final_df.columns:
        # datetime 타입인 경우에만 dt.strftime 사용
        if pd.api.types.is_datetime64_any_dtype(final_df[col]):
            final_df[col] = final_df[col].dt.strftime('%Y-%m-%d')
        else:
            # 이미 문자열인 경우 그대로 유지
            final_df[col] = final_df[col].astype(str)

# NaN 값을 빈 문자열로 변환 (단계별로 처리)
output_data = final_df.fillna('')
output_data = output_data.astype(str)

dest_ws.clear()
dest_ws.update(
    [output_data.columns.tolist()] +
    output_data.values.tolist()
)

print('✅ 날짜별 핫딜 상위 50개 선정 완료')
