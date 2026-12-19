package com.neuedu.pmf.controller;

import com.neuedu.pmf.annotation.RequireRole;
import com.neuedu.pmf.common.ResultCode;
import com.neuedu.pmf.common.ResultData;
import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.service.UserService;
import com.neuedu.pmf.util.AesUtil;
import com.neuedu.pmf.util.ExcelExportUtil;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

import java.util.ArrayList;
import java.util.Map;

@RestController
@RequestMapping("/user")
public class UserController {

    @Autowired
    private UserService userService;

    @Autowired
    private ExcelExportUtil excelExportUtil;
    
    //返回整用户列表
    @GetMapping("/personnel")
    public ResultData userList() {
        ArrayList<User> users = userService.list();

        return ResultData.success(users);
    }


    //创建新的用户
    @PostMapping()
    public ResultData save(@RequestBody User user) {
        boolean flag = userService.save(user);
        if(flag) {
            //ResultData resultData = new ResultData(200, "操作成功", null);
            return ResultData.success();
        }
        //ResultData resultData = new ResultData(700, "保存失败", null);
        return ResultData.fail(ResultCode.FAILED);
    }

    //根据id查找用户
    @GetMapping("/{userId}")
    public ResultData getUser(@PathVariable("userId") Integer id) {
        User user = userService.getById(id);
        return ResultData.success(user);
    }

    //根据id删除用户
    @DeleteMapping("/{id}")
    public ResultData delete(@PathVariable("id") Integer id) {
        boolean flag =  userService.delete(id);
        if(flag) {
            return ResultData.success();
        }
        return ResultData.fail(ResultCode.FAILED);
    }

    //导出excel表格
    @GetMapping("/excel")
    public void excel(HttpServletResponse response) {
        ArrayList<User> users = userService.list();
        excelExportUtil.exportExcel(response, users, User.class, "用户列表", "用户列表1");
    }

    //更新用户信息（含 AES 解密密码字段）
    @PutMapping
    public ResultData update(@RequestBody User user) {
        // 如果密码字段是 AES 密文，先解密
        String pwd = user.getPassword();
        if (pwd != null && !pwd.isEmpty() && !pwd.startsWith("$2")) {
            String decrypted = AesUtil.decrypt(pwd);
            if (decrypted != null) {
                user.setPassword(decrypted);
            }
        }
        boolean flag = userService.update(user);
        if (flag) {
            return ResultData.success();
        }
        return ResultData.fail(ResultCode.FAILED);
    }

    //更新个人信息（含密码修改验证 + AES 解密）
    @PutMapping("/profile")
    public ResultData updateProfile(@RequestBody Map<String, Object> params) {
        // AES 解密旧密码和新密码
        String oldPasswordEnc = (String) params.get("old_password");
        String newPasswordEnc = (String) params.get("new_password");
        if (oldPasswordEnc != null && !oldPasswordEnc.isEmpty()) {
            params.put("old_password", AesUtil.decrypt(oldPasswordEnc));
        }
        if (newPasswordEnc != null && !newPasswordEnc.isEmpty()) {
            params.put("new_password", AesUtil.decrypt(newPasswordEnc));
        }

        User updatedUser = userService.updateProfile(params);
        if (updatedUser == null) {
            return ResultData.fail(700, "旧密码错误或用户不存在");
        }
        return ResultData.success(updatedUser);
    }

    @GetMapping("/inspectors")
    public ResultData getInspectors() {
        return ResultData.success(userService.listByPosition("质检员"));
    }

    @GetMapping("/warehouseStaff")
    public ResultData getWarehouseStaff() {
        return ResultData.success(userService.listByPosition("仓库员工"));
    }

    @GetMapping("/checkers")
    public ResultData getCheckers() {
        return ResultData.success(userService.listByPosition("仓库员工"));
    }

    // 安全整改：密码批量迁移属于高危操作，必须登录且职位包含“主管”才能执行（@RequireRole 示例，
    // 该接口已从 JwtAuthenticationFilter 的白名单中移除）
    @RequireRole("主管")
    @PostMapping("/migratePasswords")
    public ResultData migratePasswords() {
        int count = userService.migratePasswords();
        return ResultData.success("已加密 " + count + " 个用户的密码");
    }

}

