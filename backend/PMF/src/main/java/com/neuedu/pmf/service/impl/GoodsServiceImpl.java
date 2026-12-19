package com.neuedu.pmf.service.impl;

import com.neuedu.pmf.common.ResultCode;
import com.neuedu.pmf.entity.Goods;
import com.neuedu.pmf.exception.BusinessException;
import com.neuedu.pmf.mapper.GoodsMapper;
import com.neuedu.pmf.service.GoodsService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.cache.annotation.CacheEvict;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

import java.util.ArrayList;

@Service
public class GoodsServiceImpl implements GoodsService {

    @Autowired
    private GoodsMapper goodsMapper;

    // 货物字典数据：读多写少，加 Redis 缓存（TTL 10 分钟，见 CacheConfig）。
    // key 固定为 'all'：本方法只返回"全部货物"，没有参数，用一个常量 key 即可。
    @Override
    @Cacheable(cacheNames = "dict:goods", key = "'all'")
    public ArrayList<Goods> list() {
        return goodsMapper.list();
    }

    @Override
    public Goods getById(Integer id) {
        return goodsMapper.findById(id);
    }

    // 缓存一致性：写操作成功后清空整个 dict:goods 缓存（字典数据量小，全清比精确失效更简单可靠）。
    // 采用 Cache-Aside 的"先改库、后清缓存"策略，清缓存失败由 CacheConfig 的 errorHandler 兜底，
    // 并最终靠 10 分钟 TTL 保证最终一致。
    @Override
    @CacheEvict(cacheNames = "dict:goods", allEntries = true)
    public boolean delete(Integer id) {
        Goods goods = goodsMapper.findById(id);
        if (goods == null) {
            throw new BusinessException(ResultCode.NOT_FOUND);
        }
        if (goods.getQuantity() != null && goods.getQuantity() > 0) {
            throw new BusinessException(ResultCode.FAILED.getCode(), "该货物数量不为0，不能删除");
        }
        return goodsMapper.deleteById(id) > 0;
    }

    // 同 delete()：新增货物成功后清空货物字典缓存
    @Override
    @CacheEvict(cacheNames = "dict:goods", allEntries = true)
    public boolean save(Goods goods) {
        goods.setQuantity(0);

        java.util.List<Integer> existingIds = goodsMapper.findAllIds();
        int newId = 1;
        for (int id : existingIds) {
            if (id == newId) {
                newId++;
            } else if (id > newId) {
                break;
            }
        }
        goods.setGoods_id(newId);

        return goodsMapper.save(goods) > 0;
    }

    // 同 delete()：更新货物成功后清空货物字典缓存
    @Override
    @CacheEvict(cacheNames = "dict:goods", allEntries = true)
    public boolean update(Goods goods) {
        return goodsMapper.update(goods) > 0;
    }
}
