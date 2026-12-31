# INT1405 — Hệ thống Phân tán | Lecture 06: Quorum-Based Key-Value Store (Voting Rules)

## (A) Thông tin chung

| Mục | Thông tin |
| :--- | :--- |
| **Trường / Khoa** | Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông - Phân viện Thành phố Hồ Chí Minh (PTITHCM) |
| **Môn học phần** | INT1405 — Hệ thống Phân tán |
| **Họ và tên sinh viên** | Nguyễn Quốc Dương |
| **Mã số sinh viên** | `N23DCCN150` |
| **Email trường cung cấp** | `n23dccn150@student.ptithcm.edu.vn` |
| **Tài khoản GitHub** | `duongnqq` (repository ở chế độ **Public** để giảng viên `lehathanh@ptithcm.edu.vn` truy cập chấm bài) |

---

## (B) Thông tin mô tả bài tập

### 1. Chương và đề bài gốc

- **Chương:** Lecture 06 — Quorum-Based Key-Value Store (Voting Rules)
- **Ngôn ngữ thực hiện:** Python 3 (chỉ dùng thư viện chuẩn — không phụ thuộc package ngoài)
- **Mô tả bài tập như đã giao:**
  - **Topic:** Quorum-Based Key-Value Store (Voting Rules)
  - **Task:** Implement and validate Gifford's quorum inequalities ($N_R + N_W > N$ and $N_W > N/2$) across simulated read/write configs.
  - **Deliverables:** Quorum validator script, read-heavy vs. balanced test cases, console trace.
- **Tiêu chí chấm điểm (100% — 10 điểm):**
  1. **Gifford Quorum Inequality Validation (45%):** Correct enforcement of $N_R + N_W > N$ and $N_W > N/2$ overlap rules.
  2. **Read/Write Configuration Tests (35%):** Demonstrates read-heavy, write-heavy, and crash-tolerance scenarios.
  3. **Documentation & Trace Output (20%):** Clear console output and concise explanation of quorum trade-offs.

---

### 2. Cơ sở lý thuyết và phân tích đánh đổi (Quorum Trade-offs)

Trong mô hình nhân bản đồng thuận theo phiếu bầu của **Gifford (1979)** với $N$ bản sao có trọng số bằng nhau ($1$ phiếu/node), mỗi thao tác đọc liên hệ $N_R$ bản sao và mỗi thao tác ghi liên hệ $N_W$ bản sao ($1 \le N_R, N_W \le N$). Hai bất đẳng thức bắt buộc để bảo đảm tính nhất quán:

1. **Quy tắc giao nhau Đọc–Ghi ($N_R + N_W > N$):**
   Mọi tập đọc $R$ và tập ghi $W$ luôn giao nhau tối thiểu $N_R + N_W - N \ge 1$ bản sao. Nhờ đó, thao tác đọc luôn thấy được ít nhất một bản sao chứa phiên bản ghi mới nhất (tránh **stale read**).
2. **Quy tắc giao nhau Ghi–Ghi ($N_W > N/2$, kiểm tra chính xác bằng số nguyên $2N_W > N$):**
   Hai tập ghi bất kỳ $W_1, W_2$ luôn giao nhau tối thiểu $2N_W - N \ge 1$ bản sao. Nhờ đó, mọi lần ghi kế tiếp đều đọc được số phiên bản cao nhất của lần ghi trước để tăng đơn điệu ($v \to v+1$) và ngăn **write–write conflict / split-brain**.
   - Với $N$ chẵn (ví dụ $N = 4$), $N_W = 2$ **không hợp lệ** vì $N_W = N/2$ không thỏa bất đẳng thức nghiêm ngặt $N_W > N/2$.

#### Đánh đổi chính (Trade-offs)

| Cấu hình ($N=5$) | $N_R$ | $N_W$ | Giao $R \cap W$ | Giao $W \cap W$ | Chịu lỗi Đọc ($N - N_R$) | Chịu lỗi Ghi ($N - N_W$) | Nhận xét |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **ROWA** | 1 | 5 | $\ge 1$ | 5 | 4 | 0 | Đọc nhanh nhất (1 node), nhưng chỉ cần 1 node lỗi là chặn ghi |
| **Read-Heavy** | 2 | 4 | $\ge 1$ | 3 | 3 | 1 | Tối ưu cho tải đọc nhiều; đọc chịu 3 lỗi, ghi chịu 1 lỗi |
| **Balanced** | 3 | 3 | $\ge 1$ | 1 | 2 | 2 | Cân bằng chi phí và chịu lỗi đọc/ghi (cùng chịu tối đa 2 node lỗi) |
| **Write-Favored** | 4 | 3 | $\ge 2$ | 1 | 1 | 2 | $N_W$ đạt mức đa số nghiêm ngặt nhỏ nhất ($\lfloor N/2 \rfloor + 1$); ưu tiên ghi chịu lỗi hơn đọc |
| **Strict-All** | 5 | 5 | 5 | 5 | 0 | 0 | Mọi bản sao luôn đồng bộ tức thì nhưng mất hoàn toàn khả năng chịu lỗi |
| **Invalid (Stale)** | 2 | 2 | 0 | 0 | 3 | 3 | Vi phạm cả 2 quy tắc: cho phép đọc dữ liệu cũ và ghi xung đột |
| **Invalid (Tie, $N=4$)** | 3 | 2 | $\ge 1$ | 0 | 1 | 2 | Thỏa quy tắc 1 nhưng vi phạm quy tắc 2: split-brain khi phân vùng mạng |

- **Đọc vs. Ghi:** Giảm $N_R$ giúp đọc nhanh và chịu lỗi cao hơn, nhưng buộc tăng $N_W$ để giữ $N_R + N_W > N$, khiến ghi chậm và dễ bị gián đoạn khi node lỗi.
- **Đối chiếu trực tiếp Slide 38 ($N = 5$ replicas):**
  - *Read-Heavy (Fast Reads)*: `NR = 1, NW = 5` (trong mã nguồn là `rowa_5`; ngoài ra bài còn kiểm thử thêm cấu hình nhẹ hơn `read_heavy_5` với `NR = 2, NW = 4`).
  - *Balanced Majority Quorum*: `NR = 3, NW = 3` (`balanced_5` — chịu tối đa 2 node crash).
  - *INVALID Configuration*: `NR = 2, NW = 2` (`invalid_stale_5` — vi phạm Quy tắc 1 như Slide 38 nhấn mạnh và về mặt toán học đồng thời vi phạm Quy tắc 2 do $2 \le 2.5$). Ngoài ra, **Scenario 6** trong trace dùng `NR = 2, NW = 3` để cô lập riêng vi phạm Quy tắc 1 (`NW = 3 > 2.5` vẫn đạt).
- **Giới hạn của cấu hình Write-Heavy:** Trong Gifford, không thể hạ $N_W \le N/2$ (ví dụ $N=5, N_R=4, N_W=2$ hoặc $N=5, N_R=5, N_W=1$ đều bị từ chối). Cấu hình tối ưu ghi hợp lệ nhỏ nhất luôn có $N_W = \lfloor N/2 \rfloor + 1$ (như `N=5, NR=4, NW=3` hoặc `N=7, NR=5, NW=4`).
- **Nhất quán vs. Sẵn sàng (CAP & PACELC — Slides 04 & 26):** Theo **PACELC**, khi có phân vùng mạng (**P**) phải chọn **A** (Availability) hoặc **C** (Consistency); ngược lại (**E**) phải chọn **L** (Latency) hoặc **C**. Trong bài lab này, khi số node sống dưới $N_R$ hoặc $N_W$, hệ thống chủ động **từ chối (ABORT)** thay vì trả dữ liệu cũ (hành vi ưu tiên **C**). Đối chiếu hệ thống thực tế trên Slide 26: **Spanner** = `PC/EC`, **Cassandra** = `PA/EL` (có thể điều chỉnh), **MongoDB** = `PC/EC`.
- **Liên hệ hệ thống thực tế (Slide 40):** **Apache Cassandra** cho phép chọn mức nhất quán điều chỉnh được (*Tunable Consistency*: `ONE`, `QUORUM`, `ALL`, `LOCAL_QUORUM`), trong đó `Read = QUORUM` và `Write = QUORUM` bảo đảm giao nhau mạnh theo quy tắc Gifford. **Google Chubby** dùng đồng thuận Paxos trên cụm **5 replicas** (cùng quy mô `N = 5` trong bài lab).
- **Read Repair:** Khi thao tác đọc phát hiện bản sao trong quorum bị tụt phiên bản, hệ thống tự sửa lỗi lười (lazy repair) để các bản sao bắt kịp mà không làm chậm đường ghi.

---

### 3. Cấu trúc mã nguồn và dữ liệu mẫu

```text
lab6/
├── quorum_validator.py          # Script kiểm tra bất đẳng thức Gifford, duyệt vét cạn cặp giao nhau & in ma trận (NR, NW)
├── quorum_kv_store.py           # Mô phỏng Quorum Key-Value Store (versioned values, read repair, crash/recover, partition)
├── run_scenarios.py             # Chương trình chạy đầy đủ các kịch bản và in log console
├── configs/
│   └── quorum_configs.json      # Dữ liệu mẫu gồm 12 cấu hình (hợp lệ & không hợp lệ)
├── tests/
│   └── test_quorum_store.py     # Bộ 12 kiểm thử tự động (unittest), kiểm chứng vét cạn N=5, NR=2, NW=4
├── logs/
│   └── sample_trace.txt         # Log console mẫu xuất từ run_scenarios.py
├── screenshots/                 # Thư mục lưu ảnh chụp màn hình minh chứng
└── README.md                    # Tài liệu hướng dẫn và báo cáo bài tập
```

---

### 4. Hướng dẫn cài đặt và thực thi chương trình

#### Yêu cầu môi trường
- **Python 3.8+** (đã kiểm thử trên **Python 3.14.0**, Windows PowerShell).
- Không cần cài đặt thêm bất kỳ thư viện ngoài nào (`pip install` không cần thiết).

#### Các bước cài đặt
```bash
git clone https://github.com/duongnqq/INT1405-Lab06-Quorum-KV-Store.git
cd INT1405-Lab06-Quorum-KV-Store
```

#### Cách thực thi

1. **Chạy validator kiểm tra 12 cấu hình mẫu và ma trận $N = 5$:**
   ```bash
   python quorum_validator.py
   ```
2. **Kiểm tra một cấu hình cụ thể $(N, N_R, N_W)$ bằng CLI:**
   ```bash
   python quorum_validator.py --n 5 --nr 2 --nw 4   # Hợp lệ (Read-Heavy), exit code 0
   python quorum_validator.py --n 4 --nr 3 --nw 2   # Không hợp lệ (biên NW == N/2), exit code 2
   python quorum_validator.py --matrix 5            # In riêng ma trận tính hợp lệ cho N=5
   ```
3. **Chạy toàn bộ các kịch bản mô phỏng (console trace):**
   ```bash
   python run_scenarios.py
   ```
   Hoặc chạy riêng từng phần để tiện theo dõi và chụp màn hình:
   ```bash
   python run_scenarios.py --section validation     # Phần 1: Bảng kiểm chứng & ma trận N=5
   python run_scenarios.py --section valid          # Phần 2: Balanced, Read-Heavy, ROWA, Write-Favored
   python run_scenarios.py --section crash          # Phần 3: Kịch bản chịu lỗi crash & ma trận 0..3 node down
   python run_scenarios.py --section anomalies      # Phần 4: Stale read (NR+NW<=N) & Split-brain (NW<=N/2)
   python run_scenarios.py --section summary        # Phần 5: Bảng tổng kết & đánh đổi
   ```
4. **Chạy bộ kiểm thử tự động (unittest):**
   ```bash
   python -m unittest discover -s tests -v
   ```

---

### 5. Kết quả kiểm thử và log mẫu

- Toàn bộ **12/12 unit tests** trong `tests/test_quorum_store.py` đều **PASS** (`OK`), bao gồm:
  - Kiểm chứng vét cạn mọi cặp $(R, W)$ và $(W_1, W_2)$ cho các cấu hình hợp lệ và tìm cặp phản ví dụ rời nhau cho cấu hình sai.
  - Xác nhận từ chối biên kiểu dữ liệu/miền giá trị (`0`, `> N`, `bool`, `float`) và biên chẵn `N=4, NR=3, NW=2`.
  - Kiểm chứng toàn diện `N=5, NR=2, NW=4` qua tất cả $\binom{5}{4} \times \binom{5}{2} = 50$ tổ hợp ghi–đọc.
  - Minh chứng `stale_read=True` ở `N=5, NR=2, NW=3` (cô lập vi phạm quy tắc 1) và `conflict_detected=True` ở `N=4, NR=3, NW=2` (cô lập vi phạm quy tắc 2 dưới phân vùng mạng).
  - Bổ sung hàm kiểm tra trọng số tổng quát (`validate_weighted_quorum`) theo bài báo Gifford (1979).
- Log console đầy đủ được lưu tại [`logs/sample_trace.txt`](logs/sample_trace.txt).

---

### 6. Ảnh chụp màn hình minh chứng (Screenshots)

#### 6.1. Kiểm chứng bất đẳng thức Gifford & ma trận hợp lệ (`N = 5`)
![Validation](screenshots/01_validation.png)

#### 6.2. Kịch bản cấu hình hợp lệ: Balanced, Read-Heavy, ROWA & Write-Favored (`N = 7`)
![Valid Scenarios](screenshots/02_valid_scenarios.png)

#### 6.3. Kịch bản chịu lỗi crash & ma trận sẵn sàng (`0..3 node down`)
![Crash Tolerance](screenshots/03_crash_tolerance.png)

#### 6.4. Vi phạm quy tắc (Stale Read, Split-Brain) & bảng tổng kết trade-offs
![Anomalies and Summary](screenshots/04_anomalies_summary.png)

#### 6.5. Kết quả bộ kiểm thử tự động (`12/12 unit tests — OK`)
![Unit Tests](screenshots/05_unit_tests.png)

---

### 7. Tài liệu tham khảo

- Lê Hà Thanh (2026–2027). *INT1405 — Distributed Systems, Lecture 06: Consistency and Replication*. Khoa CNTT 2, PTITHCM.
- Tanenbaum, A. S., & van Steen, M. *Distributed Systems: Principles and Paradigms* (2nd Edition), Chapter 7 (Sections 7.1–7.5).
- Gifford, D. K. (1979). *Weighted Voting for Replicated Data*. Proceedings of SOSP '79, 150–162.
- Abadi, D. J. (2012). *Consistency Tradeoffs in Modern Distributed Database System Design: CAP is Only Part of the Story*. Computer, 45(2), 37–42. *(PACELC Theorem)*
- DeCandia, G., Hastorun, D., Jampani, M., et al. (2007). *Dynamo: Amazon's Highly Available Key-Value Store*. Proceedings of SOSP '07, 205–220.
- Lakshman, A., & Malik, P. (2010). *Cassandra: A Decentralized Structured Storage System*. ACM SIGOPS Operating Systems Review, 44(2), 35–40.
- Kleppmann, M. *Designing Data-Intensive Applications* — Chapter 5: Replication (Quorums for Reading and Writing). *(tài liệu đọc thêm)*
