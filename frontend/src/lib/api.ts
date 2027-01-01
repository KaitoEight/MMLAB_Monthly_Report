/** Read API failures from FastAPI, Starlette and non-JSON proxy responses. */
export async function readApiResponse(response:Response):Promise<any>{
 let data:any=null;
 try { data=await response.json(); } catch { /* An HTML/plain-text error is not JSON. */ }
 if(!response.ok){
  const details=typeof data?.error==='string'?data.error:typeof data?.detail==='string'?data.detail:
   Array.isArray(data?.detail)?data.detail.map((e:any)=>`${Array.isArray(e.loc)?e.loc.join('.'):'Dữ liệu'}: ${e.msg||'Không hợp lệ'}`).join('; '):'';
  const hint=response.status===405?'Chức năng này chưa dùng được trên bản đang chạy. Hãy tải lại trang; nếu vẫn lỗi, báo quản trị viên.':
   response.status===401?'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.':
   response.status===404?'Không tìm thấy dữ liệu này. Hãy tải lại trang để xem danh sách mới nhất.':
   response.status===422?'Dữ liệu chưa hợp lệ. Kiểm tra lại các ô đã nhập.':
   response.status>=500?'Máy chủ đang gặp lỗi. Thử lại sau ít phút; nếu vẫn lỗi, báo quản trị viên.':'Yêu cầu không thành công.';
  throw Error(`${details?details+'. ':''}${hint} (Mã lỗi ${response.status})`);
 }
 if(data===null)throw Error(`Không nhận được phản hồi hợp lệ từ máy chủ. Hãy tải lại trang; nếu vẫn lỗi, báo quản trị viên. (Mã lỗi ${response.status})`);
 return data;
}
