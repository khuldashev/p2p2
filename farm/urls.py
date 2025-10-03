from django.urls import path
from .views import (
    TreeList, TreeDetail, TreeWater,
    OrderList, OrderDetail, OrderCancel,
    TransactionList,TreeAutoWater,TreeFertilize,
    TreeUpgrade, StakingView,SpecialTreeBuy, AdminAnalyticsView,DonationView,AdSlotList,AdPurchaseView,ProfileAPIView
)


urlpatterns = [
    path("trees/", TreeList.as_view(), name="tree-list"),       
    path("trees/<int:pk>/", TreeDetail.as_view(), name="tree-detail"), 
    path("trees/<int:pk>/water/", TreeWater.as_view(), name="tree-water"),
    path("orders/", OrderList.as_view(), name="order-list"),
    path("orders/<int:pk>/", OrderDetail.as_view(), name="order-detail"),
    path("orders/<int:pk>/cancel/", OrderCancel.as_view(), name="order-cancel"),
    path("transactions/", TransactionList.as_view(), name="transaction-list"),
    path("trees/<int:pk>/auto-water/", TreeAutoWater.as_view(), name="tree-auto-water"),
    path("trees/<int:pk>/fertilize/",  TreeFertilize.as_view(), name="tree-fertilize"),
    path("trees/<int:pk>/upgrade/",    TreeUpgrade.as_view(),   name="tree-upgrade"),
    path("staking/",StakingView.as_view(),   name="staking"),
    path("special-trees/buy/<str:kind>/", SpecialTreeBuy.as_view(), name="special-tree-buy"),
    path("admin/analytics/", AdminAnalyticsView.as_view(), name="admin-analytics"),
    path('donations/', DonationView.as_view(), name='donation'),
    path('ads/slots/', AdSlotList.as_view(), name='ad-slot-list'),
    path('ads/purchase/', AdPurchaseView.as_view(), name='ad-purchase'),
    path('api/profile/', ProfileAPIView.as_view(), name='profile'),
]
